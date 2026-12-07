"""AscNet Launcher's persisted local build and runtime conventions."""
from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import psutil


MACOS_REUSE_MONGO_PORT = 27017
MACOS_REUSE_SERVER_PORTS = (8080, 2335)


class LauncherDatabaseError(RuntimeError):
    """The database selected for this GM session can no longer be verified."""


def _listening(port: int) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.25):
            return True
    except OSError:
        return False


def _build_server_processes(build: LauncherBuild) -> Iterator[psutil.Process]:
    for process in psutil.process_iter(['exe', 'cmdline']):
        try:
            exe = process.info.get('exe')
            args = process.info.get('cmdline') or []
            if (exe and Path(exe).resolve() == build.dotnet and len(args) >= 2
                    and Path(args[1]).is_absolute() and Path(args[1]).resolve() == build.server_dll):
                yield process
        except (psutil.Error, OSError, ValueError):
            continue


def running_under_wine() -> bool:
    """Use the same ntdll export probe as AscNet Launcher."""
    if os.name != 'nt':
        return False
    import ctypes
    try:
        return getattr(ctypes.WinDLL('ntdll'), 'wine_get_version', None) is not None
    except OSError:
        return False


def default_launcher_path() -> str:
    if sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Application Support'
    elif local_app_data := os.environ.get('LOCALAPPDATA'):
        base = Path(local_app_data)
    else:
        return ''
    preferences = base / 'AscNet' / 'Launcher' / 'settings.json'
    try:
        data = json.loads(preferences.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        data = {}
    except (OSError, ValueError) as error:
        raise ValueError(f'Cannot read Launcher settings at {preferences}; set ASCNET_LAUNCHER_PATH explicitly') from error
    if not isinstance(data, dict):
        raise ValueError(f'Invalid Launcher settings at {preferences}; set ASCNET_LAUNCHER_PATH explicitly')
    custom = data.get('localRoot')
    if custom is not None:
        if not isinstance(custom, str) or not (path := Path(custom)).is_absolute() or path.parent == path:
            raise ValueError(f'Invalid localRoot at {preferences}; set ASCNET_LAUNCHER_PATH explicitly')
        if not (path / 'build-state.json').is_file():
            raise ValueError(f'No build-state.json in Launcher localRoot {path}; complete Launcher Setup first')
        return str(path)
    return str(base / 'AscNetLauncher' / 'local')


@dataclass(frozen=True)
class LauncherBuild:
    root: Path
    server_directory: Path
    resource_directory: Path
    dotnet: Path
    mongod: Path
    sdk_port: int
    game_port: int
    mongo_port: int

    @property
    def server_dll(self) -> Path:
        return self.server_directory / 'AscNet.dll'

    @property
    def config_path(self) -> Path:
        return self.resource_directory / 'Configs' / 'config.json'

    @property
    def persistent_config_path(self) -> Path:
        return self.root / 'config.json'

    @property
    def config_editor_path(self) -> Path:
        return self.persistent_config_path if sys.platform == 'darwin' else self.config_path

    @property
    def origin(self) -> str:
        return f'http://127.0.0.1:{self.sdk_port}'

    @property
    def server_command(self) -> list[str]:
        return [str(self.dotnet), str(self.server_dll), '--urls', self.origin]

    @property
    def mongo_command(self) -> list[str]:
        command = [str(self.mongod), '--bind_ip', '127.0.0.1', '--dbpath',
                   str(self.root / 'data' / 'mongo'), '--port', str(self.mongo_port)]
        if running_under_wine():
            command.extend(['--setParameter', 'diagnosticDataCollectionEnabled=false'])
        return command

    def validate_config(self, config: dict, *, runtime: bool = False) -> None:
        if not isinstance(config, dict):
            raise ValueError('Launcher configuration must be a JSON object')
        for name, port in (('GameServer', self.game_port), ('Database', self.mongo_port)):
            value = config.get(name, {})
            allowed = {port}
            if runtime and name == 'Database' and sys.platform == 'darwin':
                allowed.add(MACOS_REUSE_MONGO_PORT)
            if (not isinstance(value, dict) or value.get('Host') != '127.0.0.1'
                    or type(value.get('Port')) is not int or value['Port'] not in allowed):
                raise ValueError(f'Launcher {name}.Host/Port must match build-state.json (127.0.0.1:{port})')
        if config.get('Database', {}).get('Name') != 'asc_net':
            raise ValueError('Launcher Database.Name must be asc_net')

    def connection_config(self) -> dict:
        if sys.platform != 'darwin':
            config = json.loads(self.config_path.read_text(encoding='utf-8-sig'))
            self.validate_config(config)
            return config

        persistent = json.loads(self.persistent_config_path.read_text(encoding='utf-8-sig'))
        self.validate_config(persistent)
        ports = {self.sdk_port, self.game_port}
        processes = list(_build_server_processes(self))
        if not processes and not any(_listening(port) for port in ports):
            # Launcher can still reuse a server on the hand-run defaults.
            # Those listeners alone say nothing about its database.
            if not all(_listening(port) for port in MACOS_REUSE_SERVER_PORTS):
                return persistent
        elif len(processes) == 1:
            process = processes[0]
            # The status endpoint doesn't identify the build or its database.
            # Confirm both listeners and that the config predates this process.
            try:
                listeners = {conn.laddr.port for conn in process.net_connections(kind='tcp4')
                             if conn.status == psutil.CONN_LISTEN and conn.laddr.ip in ('127.0.0.1', '0.0.0.0')}
                if ports <= listeners and Path(process.cwd()).resolve() == self.resource_directory:
                    with self.config_path.open(encoding='utf-8-sig') as file:
                        runtime = json.load(file)
                        if os.fstat(file.fileno()).st_mtime <= process.create_time():
                            self.validate_config(runtime, runtime=True)
                            if process.is_running():
                                return runtime
            except (OSError, ValueError, psutil.Error):
                pass

        raise LauncherDatabaseError(
            'Cannot verify which MongoDB AscNet is using. If Launcher is starting, wait until it is ready '
            'and restart GM. If it is reusing an external server, disable Launcher discovery '
            '(ASCNET_LAUNCHER_PATH="") and configure the verified connection.'
        )

    def install_runtime_config(self) -> None:
        source = self.persistent_config_path
        content = source.read_bytes()
        self.validate_config(json.loads(content))
        target = self.server_directory / 'Configs' / 'config.json'
        if target.is_file() and target.read_bytes() == content:
            return
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
                temporary = Path(file.name)
                file.write(content)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


def load_launcher_build(path: str) -> LauncherBuild | None:
    if not path:
        return None
    root = Path(path).expanduser().resolve()
    state = root / 'build-state.json'
    if not state.is_file():
        return None
    try:
        data = json.loads(state.read_text(encoding='utf-8-sig'))
        if data['schemaVersion'] != 1:
            raise ValueError('unsupported schemaVersion')
        ports = [data[key] for key in ('sdkPort', 'gamePort', 'mongoPort')]
        if any(type(port) is not int or not 1 <= port <= 65535 for port in ports) or len(set(ports)) != 3:
            raise ValueError('ports must be distinct integers between 1 and 65535')
        directories = []
        for key in ('serverDirectory', 'resourceDirectory'):
            directory = Path(data[key])
            if not directory.is_absolute() or not directory.is_dir() or not directory.resolve().is_relative_to(root):
                raise ValueError(f'{key} must be an existing absolute directory beneath {root}. '
                                 'If the library was moved, open Launcher to repair its saved paths first')
            directories.append(directory.resolve())
        executables = []
        for key in ('dotnet', 'mongod'):
            executable = Path(data[key])
            if not executable.is_absolute() or not executable.is_file():
                raise ValueError(f'{key} must be an existing absolute executable')
            executables.append(executable.resolve())
        build = LauncherBuild(root, *directories, *executables, *ports)
        if not build.server_dll.is_file():
            raise ValueError('serverDirectory does not contain AscNet.dll')
        config = json.loads(build.config_editor_path.read_text(encoding='utf-8-sig'))
        build.validate_config(config)
        return build
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f'Invalid Launcher build at {state}: {error}') from error
