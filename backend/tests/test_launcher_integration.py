import json
from io import BytesIO
from pathlib import Path
import socket
from types import SimpleNamespace

import pytest

from backend.app.config import Settings
from backend.app import launcher
from backend.app.launcher import load_launcher_build
from backend.app.services import launcher_runtime
from backend.app.services.launcher_runtime import LauncherRuntime, matching_servers
from backend.app.services.server_control import ServerController


@pytest.fixture(params=['windows', 'macos'])
def local_build(tmp_path, monkeypatch, request):
    macos = request.param == 'macos'
    monkeypatch.setattr(launcher, 'sys', SimpleNamespace(platform='darwin' if macos else 'win32'))
    monkeypatch.setattr(launcher, '_listening', lambda _: False)
    monkeypatch.setattr(launcher.psutil, 'process_iter', lambda *args: [])
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    base = tmp_path / 'Library' / 'Application Support' if macos else tmp_path
    root = base / 'AscNetLauncher' / 'local'
    revision = '3c0383eeb9ac498bd6ccab755c1526f846357f89'
    server = root / 'build' / revision / 'server'
    (server / 'Configs').mkdir(parents=True)
    dotnet = 'dotnet' if macos else 'dotnet.exe'
    mongod = 'mongod' if macos else 'mongod.exe'
    for name in ('AscNet.dll', dotnet, mongod):
        (server / name).touch()
    config = {'GameServer': {'Host': '127.0.0.1', 'Port': 42002},
              'Database': {'Host': '127.0.0.1', 'Port': 42003, 'Name': 'asc_net'},
              'SDKServer': {'HttpPort': 80}}
    (server / 'Configs' / 'config.json').write_text(json.dumps(config), encoding='utf-8')
    (root / 'config.json').write_text(json.dumps(config), encoding='utf-8')
    state = {'schemaVersion': 1, 'revision': revision, 'repository': 'reiserFSs/InfiniteLoop',
             'serverDirectory': str(server), 'resourceDirectory': str(server), 'patchDirectory': str(server.parent / 'patch'),
             'dotnet': str(server / dotnet), 'mongod': str(server / mongod),
             'sdkPort': 42001, 'gamePort': 42002, 'mongoPort': 42003}
    (root / 'build-state.json').write_text(json.dumps(state), encoding='utf-8')
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.delenv('ASCNET_LAUNCHER_PATH', raising=False)
    monkeypatch.delenv('ENABLE_SERVER_MANAGEMENT', raising=False)
    return load_launcher_build(str(root))


@pytest.mark.parametrize('platform,localappdata,expected', [
    ('win32', True, 'windows'),
    ('win32', False, ''),
    ('darwin', True, 'macos'),
    ('darwin', False, 'macos'),
    ('linux', False, ''),
])
def test_default_launcher_path_by_platform(tmp_path, monkeypatch, platform, localappdata, expected):
    monkeypatch.setattr(launcher, 'sys', SimpleNamespace(platform=platform))
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    if localappdata:
        monkeypatch.setenv('LOCALAPPDATA', str(tmp_path / 'windows'))
    else:
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
    base = tmp_path / 'windows' if expected == 'windows' else tmp_path / 'Library' / 'Application Support'
    assert launcher.default_launcher_path() == (str(base / 'AscNetLauncher' / 'local') if expected else '')


def test_explicit_launcher_path_precedence(local_build, tmp_path, monkeypatch):
    missing = str(tmp_path / 'missing launcher')
    monkeypatch.setenv('ASCNET_LAUNCHER_PATH', missing)
    assert Settings().launcher_build is None
    assert Settings({'ASCNET_LAUNCHER_PATH': str(local_build.root)}).launcher_build == local_build
    monkeypatch.setenv('ASCNET_LAUNCHER_PATH', str(local_build.root))
    assert Settings().launcher_build == local_build
    assert Settings({'ASCNET_LAUNCHER_PATH': ''}).launcher_build is None


def test_launcher_custom_root_and_moved_paths(local_build, tmp_path):
    base = local_build.root.parent.parent
    preferences = base / 'AscNet' / 'Launcher' / 'settings.json'
    preferences.parent.mkdir(parents=True)
    custom = tmp_path / 'Custom library 存档'
    preferences.write_text(json.dumps({'localRoot': str(custom)}), encoding='utf-8')
    with pytest.raises(ValueError, match='complete Launcher Setup'):
        Settings()
    assert Settings({'ASCNET_LAUNCHER_PATH': ''}).launcher_build is None
    assert Settings({'ASCNET_LAUNCHER_PATH': str(local_build.root)}).launcher_build == local_build

    local_build.root.rename(custom)
    state_path = custom / 'build-state.json'
    original = state_path.read_text(encoding='utf-8')
    with pytest.raises(ValueError, match='library was moved'):
        Settings()
    assert state_path.read_text(encoding='utf-8') == original
    state = json.loads(original)
    for key in ('serverDirectory', 'resourceDirectory', 'dotnet', 'mongod'):
        state[key] = str(custom / Path(state[key]).relative_to(local_build.root))
    state_path.write_text(json.dumps(state), encoding='utf-8')
    settings = Settings()
    build = settings.launcher_build
    assert build.root == custom
    assert build.config_editor_path.is_relative_to(custom)
    assert str(custom / 'data' / 'mongo') in build.mongo_command
    assert settings.mongo_port == local_build.mongo_port


def test_default_discovery_overrides_paths_ports_and_uri(local_build):
    settings = Settings({'SERVER_PATH': 'wrong', 'SERVER_BINARY_FILE': 'wrong.exe',
                         'SDK_SERVER_PORT': 1, 'GAME_SERVER_PORT': 2,
                         'MONGO_PORT': 3, 'MONGO_URI': 'mongodb://wrong:1/other'})
    assert settings.launcher_build == local_build
    assert settings.server_path == str(local_build.server_directory)
    assert settings.server_config_path == local_build.config_editor_path
    assert settings.server_binary_file == 'AscNet.dll'
    assert not settings.enable_server_management
    assert (settings.sdk_server_port, settings.game_server_port, settings.mongo_port) == (42001, 42002, 42003)
    assert settings.sdk_server_scheme == 'http'
    assert '127.0.0.1:42003/asc_net' in settings.build_mongo_uri()
    assert ServerController(settings).controls_visible()


def test_disabled_controls_keep_auto_database_connection(local_build):
    settings = Settings({'ENABLE_SERVER_MANAGEMENT': 'false'})
    assert not settings.enable_server_management
    assert settings.mongo_port == local_build.mongo_port


@pytest.mark.parametrize('launcher_path', [None, ''])
def test_management_flag_respects_environment_and_cli(local_build, monkeypatch, launcher_path):
    options = {} if launcher_path is None else {'ASCNET_LAUNCHER_PATH': launcher_path}
    assert not Settings(options).enable_server_management
    monkeypatch.setenv('ENABLE_SERVER_MANAGEMENT', 'true')
    assert Settings(options).enable_server_management
    assert not Settings({**options, 'ENABLE_SERVER_MANAGEMENT': 'false'}).enable_server_management
    monkeypatch.setenv('ENABLE_SERVER_MANAGEMENT', 'false')
    assert Settings({**options, 'ENABLE_SERVER_MANAGEMENT': 'true'}).enable_server_management


def test_empty_path_disables_discovery_and_missing_state_falls_back(local_build, tmp_path):
    for value in ('', str(tmp_path / 'missing')):
        settings = Settings({'ASCNET_LAUNCHER_PATH': value, 'SERVER_PATH': str(tmp_path / 'other'),
                             'MONGO_PORT': 12345})
        assert settings.launcher_build is None
        assert settings.mongo_port == 12345


@pytest.mark.parametrize('change', [{'sdkPort': 42003}, {'mongoPort': 0}, {'schemaVersion': 2},
                                   {'serverDirectory': 'relative'}])
def test_present_invalid_state_reports_error(local_build, change):
    path = local_build.root / 'build-state.json'
    state = json.loads(path.read_text())
    state.update(change)
    path.write_text(json.dumps(state))
    with pytest.raises(ValueError, match='Invalid Launcher build'):
        Settings()


@pytest.mark.parametrize('client', [None,
                                   {'Debug': False, 'ShowInspector': False},
                                   {'Debug': True, 'ShowInspector': False},
                                   {'Debug': False, 'ShowInspector': True},
                                   {'Debug': True, 'ShowInspector': True}],
                         ids=['defaults', 'disabled', 'debug', 'inspector', 'both'])
def test_config_save_preserves_build_ports_and_client_options(local_build, client):
    settings = Settings()
    config = json.loads(settings.read_server_config_text())
    config['VerboseLevel'] = 'Information'
    if client is not None:
        config['Client'] = client
    text = json.dumps(config)
    settings.write_server_config_text(text)
    settings.reload_server_runtime_config()
    assert settings.read_server_config_text() == text
    assert (local_build.root / 'config.json').read_text() == text
    assert settings.sdk_server_port == local_build.sdk_port
    assert Settings().read_server_config_text() == text
    if client is not None:
        config['Client'] = {key: not value for key, value in client.items()}
        text = json.dumps(config)
        settings.write_server_config_text(text)
        settings.reload_server_runtime_config()
        assert settings.read_server_config_text() == text
        assert (local_build.root / 'config.json').read_text() == text
    config['Database']['Port'] = 27017
    with pytest.raises(ValueError, match='must match'):
        settings.write_server_config_text(json.dumps(config))
    assert settings.read_server_config_text() == text


@pytest.fixture
def mac_runtime(local_build, monkeypatch, request):
    if request.node.callspec.params['local_build'] != 'macos':
        pytest.skip('macOS Launcher reuse')
    build = local_build
    live_ports = set()
    processes = []
    monkeypatch.setattr(launcher, '_listening', live_ports.__contains__)
    monkeypatch.setattr(launcher.psutil, 'process_iter', lambda *args: processes)

    def start(mongo_port, *, ports=None, config_after_start=False):
        config = json.loads(build.persistent_config_path.read_text())
        config['Database']['Port'] = mongo_port
        build.config_path.write_text(json.dumps(config))
        configured_ports = (build.sdk_port, build.game_port) if ports is None else ports
        live_ports.update(configured_ports)
        created = build.config_path.stat().st_mtime + (-1 if config_after_start else 1)
        processes[:] = [SimpleNamespace(
            info={'exe': str(build.dotnet), 'cmdline': [str(build.dotnet), str(build.server_dll)]},
            cwd=lambda: str(build.resource_directory), create_time=lambda: created, is_running=lambda: True,
            net_connections=lambda **_: [SimpleNamespace(status=launcher.psutil.CONN_LISTEN,
                laddr=SimpleNamespace(ip='127.0.0.1', port=port)) for port in configured_ports],
        )]

    return build, live_ports, processes, start


def test_macos_running_build_with_reused_mongo(mac_runtime):
    build, _, _, start = mac_runtime
    start(27017)
    settings = Settings()
    assert settings.mongo_port == 27017
    assert '127.0.0.1:27017/asc_net' in settings.build_mongo_uri()
    assert json.loads(settings.read_server_config_text())['Database']['Port'] == build.mongo_port
    runtime = build.config_path.read_bytes()
    config = json.loads(settings.read_server_config_text())
    config['VerboseLevel'] = 'Information'
    settings.write_server_config_text(json.dumps(config))
    assert build.config_path.read_bytes() == runtime
    assert json.loads(build.persistent_config_path.read_text()) == config


def test_macos_stale_runtime_and_database_change_require_restart(mac_runtime, monkeypatch):
    from backend.app import db

    build, live_ports, processes, start = mac_runtime
    start(27017)
    live_ports.clear()
    processes.clear()
    settings = Settings()
    assert f'127.0.0.1:{build.mongo_port}/asc_net' in settings.build_mongo_uri()
    start(build.mongo_port)
    assert settings.build_mongo_uri()
    start(27017)
    monkeypatch.setattr(db, 'AsyncIOMotorClient', lambda *args, **kwargs: pytest.fail('must not open MongoDB'))
    with pytest.raises(launcher.LauncherDatabaseError, match='Restart GM'):
        db.create_mongo_client(settings)
    with pytest.raises(launcher.LauncherDatabaseError, match='Restart GM'):
        settings.reload_server_runtime_config()
    restarted = Settings()
    assert restarted.mongo_port == 27017
    live_ports.clear()
    processes.clear()
    with pytest.raises(launcher.LauncherDatabaseError, match='Restart GM'):
        restarted.build_mongo_uri()


@pytest.mark.parametrize('case', ['external-default', 'other-build', 'starting', 'late-config', 'unexpected-port'])
def test_macos_unverified_server_blocks_database_access(mac_runtime, case):
    build, live_ports, processes, start = mac_runtime
    settings = Settings()
    if case == 'external-default':
        live_ports.update((8080, 2335))
    elif case == 'other-build':
        start(27017)
        processes[0].info['cmdline'][1] = str(build.server_dll.with_name('Other.dll'))
    elif case == 'starting':
        start(27017, ports=())
    elif case == 'late-config':
        start(27017, config_after_start=True)
    else:
        start(27018)
    for operation in (Settings, settings.build_mongo_uri):
        with pytest.raises(launcher.LauncherDatabaseError, match='ASCNET_LAUNCHER_PATH'):
            operation()


def test_windows_runtime_still_requires_the_build_mongo_port(local_build):
    if launcher.sys.platform != 'win32':
        pytest.skip('Windows Launcher')
    config = json.loads(local_build.config_path.read_text())
    config['Database']['Port'] = 27017
    local_build.config_path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match='must match'):
        Settings()


def test_exact_dotnet_and_dll_process_matching(local_build, monkeypatch):
    def process(pid, exe, dll):
        return SimpleNamespace(pid=pid, info={'exe': str(exe), 'cmdline': [str(exe), str(dll)]})
    processes = [process(1, local_build.dotnet, local_build.server_dll),
                 process(2, local_build.dotnet, local_build.server_directory / 'Other.dll'),
                 process(3, local_build.server_directory / 'other-dotnet.exe', local_build.server_dll)]
    monkeypatch.setattr(launcher_runtime.os, 'getpid', lambda: 999)
    monkeypatch.setattr(launcher_runtime.psutil, 'process_iter', lambda fields: processes)
    assert matching_servers(local_build) == [processes[0]]


class FakeStdin:
    def __init__(self, events):
        self.events = events

    def write(self, value):
        self.events.append(('stdin', value))

    def flush(self):
        pass

    def close(self):
        pass


class FakeChild:
    def __init__(self, label, events):
        self.label = label
        self.events = events
        self.stdin = FakeStdin(events)
        self.stdout = BytesIO()
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout):
        self.events.append(('wait', self.label))
        self.returncode = 0


def test_startup_contract_and_owned_shutdown_order(local_build, monkeypatch):
    runtime = LauncherRuntime(local_build)
    events = []
    calls = []
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(runtime, '_matching_mongo', lambda: False)

    class Listener:
        def setsockopt(self, *args):
            pass

        def bind(self, address):
            pass

        def listen(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(launcher_runtime.socket, 'socket', Listener)

    def spawn(command, **kwargs):
        label = 'mongo' if command[0] == str(local_build.mongod) else 'server'
        events.append(('start', label))
        calls.append((command, kwargs))
        return FakeChild(label, events)

    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', spawn)
    monkeypatch.setattr(runtime, '_wait', lambda child, ready, label: events.append(('ready', label)))
    monkeypatch.setattr(launcher_runtime.subprocess, 'run', lambda command, **kwargs: events.append(('helper', command)))
    runtime.start()
    assert [entry[:2] for entry in events] == [('start', 'mongo'), ('ready', 'MongoDB'),
                                              ('start', 'server'), ('ready', 'AscNet')]
    assert calls[0][0] == local_build.mongo_command
    assert calls[1][0] == local_build.server_command
    assert calls[1][1]['cwd'] == str(local_build.resource_directory)
    env = calls[1][1]['env']
    assert env['ASCNET_MANAGED_STDIN'] == '1'
    assert env['ASCNET_PUBLIC_HTTP_ORIGIN'] == local_build.origin
    assert env['ASCNET_GAME_BIND_ADDRESS'] == '127.0.0.1'
    runtime.stop()
    assert events[4:6] == [('stdin', b'shutdown\n'), ('wait', 'server')]
    assert events[6][0] == 'helper' and events[6][1][-2:] == ['--shutdown-local-mongo', '42003']
    assert events[7] == ('wait', 'mongo')
    assert runtime.server is None and runtime.mongo is None


def test_occupied_port_prevents_any_launch(local_build, monkeypatch):
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen()
    from dataclasses import replace
    runtime = LauncherRuntime(replace(local_build, sdk_port=listener.getsockname()[1]))
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(runtime, '_matching_mongo', lambda: False)
    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('must not spawn'))
    try:
        with pytest.raises(OSError):
            runtime.start()
        assert runtime.mongo is None and runtime.server is None
    finally:
        listener.close()


def test_existing_launcher_server_is_reused_without_ownership(local_build, monkeypatch):
    runtime = LauncherRuntime(local_build)
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [object()])
    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('must not spawn'))
    runtime.start()
    runtime.stop()
    assert runtime.server is None and runtime.mongo is None


def test_failure_after_mongo_start_cleans_owned_database(local_build, monkeypatch):
    runtime = LauncherRuntime(local_build)
    events = []
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(runtime, '_matching_mongo', lambda: False)
    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', lambda *args, **kwargs: FakeChild('mongo', events))
    monkeypatch.setattr(runtime, '_wait', lambda *args: (_ for _ in ()).throw(RuntimeError('not ready')))
    monkeypatch.setattr(launcher_runtime.subprocess, 'run', lambda *args, **kwargs: events.append('shutdown helper'))
    with pytest.raises(RuntimeError, match='not ready'):
        runtime.start()
    assert events == ['shutdown helper', ('wait', 'mongo')]
    assert runtime.mongo is None and runtime.server is None


def test_existing_mongo_is_not_stopped_on_server_start_failure(local_build, monkeypatch):
    runtime = LauncherRuntime(local_build)
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(runtime, '_matching_mongo', lambda: True)
    monkeypatch.setattr(launcher_runtime, '_tcp_ready', lambda _: True)
    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', lambda *args, **kwargs: (_ for _ in ()).throw(OSError('spawn failed')))
    monkeypatch.setattr(launcher_runtime.subprocess, 'run', lambda *args, **kwargs: pytest.fail('external MongoDB must remain running'))
    with pytest.raises(OSError, match='spawn failed'):
        runtime.start()
    assert runtime.mongo is None and runtime.server is None


def test_wine_mongo_arguments_keep_native_behavior(local_build, monkeypatch):
    from backend.app import launcher
    monkeypatch.setattr(launcher, 'running_under_wine', lambda: False)
    native = local_build.mongo_command
    assert '--setParameter' not in native
    monkeypatch.setattr(launcher, 'running_under_wine', lambda: True)
    assert local_build.mongo_command == [*native, '--setParameter', 'diagnosticDataCollectionEnabled=false']


@pytest.mark.parametrize('body,length,expected', [
    (b'{"schemaVersion":1}', None, True),
    (b'{"schemaVersion":1}', '19', True),
    (b'{"schemaVersion":1}', '20', False),
    (b'{"schemaVersion":1}', '65537', False),
    (b'x' * 65537, None, False),
    (b'[]', None, False),
    (b'not json', None, False),
    (b'{"schemaVersion":2}', None, False),
], ids=['no-length', 'exact-length', 'truncated', 'large-header', 'large-body', 'array', 'invalid-json', 'wrong-version'])
def test_status_response_is_bounded_and_complete(local_build, monkeypatch, body, length, expected):
    from io import BytesIO
    response = BytesIO(body)
    response.headers = {} if length is None else {'Content-Length': length}
    monkeypatch.setattr(launcher_runtime, '_tcp_ready', lambda _: True)
    monkeypatch.setattr(launcher_runtime.urllib.request, 'build_opener',
                        lambda *args: SimpleNamespace(open=lambda *args, **kwargs: response))
    assert LauncherRuntime(local_build)._server_ready() is expected


@pytest.mark.parametrize('client', [None,
                                   {'Debug': False, 'ShowInspector': False},
                                   {'Debug': True, 'ShowInspector': False},
                                   {'Debug': False, 'ShowInspector': True},
                                   {'Debug': True, 'ShowInspector': True}],
                         ids=['defaults', 'disabled', 'debug', 'inspector', 'both'])
def test_start_installs_persistent_config_before_spawning(local_build, monkeypatch, client):
    settings = Settings()
    config = json.loads((local_build.root / 'config.json').read_text())
    config['VerboseLevel'] = 'Normal'
    if client is not None:
        config['Client'] = client
    content = json.dumps(config).encode()
    (local_build.root / 'config.json').write_bytes(content)
    # Launcher mod toggles change the persistent copy after GM settings were loaded.
    assert local_build.config_path.read_bytes() != content
    runtime = LauncherRuntime(local_build)
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(runtime, '_matching_mongo', lambda: True)
    monkeypatch.setattr(launcher_runtime, '_tcp_ready', lambda _: True)
    monkeypatch.setattr(runtime, '_wait', lambda *args: None)

    def spawn(*args, **kwargs):
        assert local_build.config_path.read_bytes() == content
        return FakeChild('server', [])

    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', spawn)
    runtime.start()
    runtime.stop()


@pytest.mark.parametrize('content', [None, b'not json', b'[]',
                                    b'{"GameServer":{"Host":"127.0.0.1","Port":1}}'])
def test_invalid_persistent_config_prevents_launch(local_build, monkeypatch, content):
    source = local_build.root / 'config.json'
    original = local_build.config_path.read_bytes()
    if content is None:
        source.unlink()
    else:
        source.write_bytes(content)
    monkeypatch.setattr(launcher_runtime, 'matching_servers', lambda _: [])
    monkeypatch.setattr(launcher_runtime.subprocess, 'Popen', lambda *args, **kwargs: pytest.fail('must not spawn'))
    with pytest.raises((OSError, ValueError)):
        LauncherRuntime(local_build).start()
    assert local_build.config_path.read_bytes() == original


def test_rotating_log_drains_real_process_and_preserves_newest_output(tmp_path):
    import subprocess
    import sys

    path = tmp_path / 'server.log'
    path.write_bytes(b'last run')
    log = launcher_runtime.RotatingLog(path, limit=4096)
    assert log.previous.read_bytes() == b'last run'
    child = subprocess.Popen([sys.executable, '-c',
                              'import sys; sys.stdout.buffer.write(b"x" * 20000 + b"newest output")'],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log.pump(child.stdout)
    assert child.wait(timeout=10) == 0
    log.finish()
    assert not log.thread.is_alive()
    assert path.read_bytes().endswith(b'newest output')
    assert path.stat().st_size <= 4096
    assert log.previous.stat().st_size == 4096
    assert b'last run' not in log.previous.read_bytes()
    assert set(tmp_path.iterdir()) == {path, log.previous}


def test_rotating_log_writes_before_process_exits(tmp_path):
    import subprocess
    import sys
    import time

    path = tmp_path / 'server.log'
    log = launcher_runtime.RotatingLog(path)
    child = subprocess.Popen([sys.executable, '-c',
                              'import sys; print("ready", flush=True); sys.stdin.buffer.read()'],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log.pump(child.stdout)
    try:
        deadline = time.monotonic() + 5
        while not path.read_bytes() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert b'ready' in path.read_bytes()
        assert child.poll() is None
    finally:
        child.stdin.close()
        child.wait(timeout=10)
        log.finish()
