from __future__ import annotations

import asyncio
import contextlib
import math
import socket

from pymongo.errors import PyMongoError

from backend.app.config import Settings
from backend.app.db import create_mongo_client
from backend.app.db.models import AccountListResponse, AccountRecord
from backend.app.db.models.accounts import ACCOUNT_COLLECTION_NAME
from backend.app.db.models.player_characters import CHARACTERS_COLLECTION_NAME
from backend.app.db.models.player_items import INVENTORY_COLLECTION_NAME
from backend.app.db.models.player_profile import PLAYER_COLLECTION_NAME
from backend.app.db.models.player_stages import STAGES_COLLECTION_NAME
from backend.app.services.api_errors import app_error, raise_http_error
from backend.app.services.db_schema_runtime import DatabaseSchemaRuntime, CompiledCollectionSchema
from backend.app.services.constants import DEFAULT_LIST_PAGE_SIZE


def _parse_account_uid(value: object) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _server_ports_are_closed(settings: Settings) -> bool:
    for host, port in ((settings.game_server_host, settings.game_server_port),
                       (settings.sdk_server_host, settings.sdk_server_port)):
        # Wildcard bind addresses refer to listeners on the local machine.
        host = {'0.0.0.0': '127.0.0.1', '::': '::1'}.get(host, host)
        try:
            with socket.create_connection((host, port), timeout=1, all_errors=True):
                return False
        except ExceptionGroup as errors:
            if not all(isinstance(error, ConnectionRefusedError) for error in errors.exceptions):
                return False
        except ConnectionRefusedError:
            continue
        except OSError:
            return False
    return True


class DatabaseAccountsService:
    def __init__(self, settings: Settings, schema_runtime: DatabaseSchemaRuntime) -> None:
        self._settings = settings
        self._schema_runtime = schema_runtime
        self._collection_schema = schema_runtime.get_collection_schema(ACCOUNT_COLLECTION_NAME)

    def _get_account_schema(self) -> CompiledCollectionSchema:
        if self._collection_schema is None:
            raise RuntimeError(f"Missing schema for collection: {ACCOUNT_COLLECTION_NAME}")
        return self._collection_schema

    def _sanitize_account_document(self, document: object, *, fill_defaults: bool = True) -> dict[str, object]:
        sanitized = self._get_account_schema().sanitize_document(document, fill_defaults=fill_defaults)
        return sanitized if isinstance(sanitized, dict) else {}

    async def account_exists(self, uid: int) -> bool:
        client = create_mongo_client(self._settings)

        try:
            collection = client[self._settings.mongo_db][ACCOUNT_COLLECTION_NAME]
            document = await collection.find_one({"uid": uid}, {"_id": 1})
        finally:
            with contextlib.suppress(Exception):
                client.close()

        return document is not None

    async def delete_account(self, uid: int) -> bool:
        if uid <= 0:
            return False
        client = create_mongo_client(self._settings)

        try:
            database = client[self._settings.mongo_db]
            accounts_collection = database[ACCOUNT_COLLECTION_NAME]
            players_collection = database[PLAYER_COLLECTION_NAME]
            characters_collection = database[CHARACTERS_COLLECTION_NAME]
            inventory_collection = database[INVENTORY_COLLECTION_NAME]
            stages_collection = database[STAGES_COLLECTION_NAME]
            boss_inshot_rank_entries_collection = database["boss_inshot_rank_entries"]

            if await accounts_collection.find_one({"uid": uid}, {"_id": 1}) is None:
                return False

            # Either player's saved side can still hold a live relationship.
            # Ignore graduated student history; it is not an active link.
            active_student = {"player_id": uid, "is_graduate": {"$ne": True}}
            remaining_player = {"player_data._id": {"$ne": uid}}
            students_to_detach = {**remaining_player, "mentor.teacher_id": uid}
            teachers_to_update = {**remaining_player, "mentor.students": {"$elemMatch": active_student}}
            mentor_link = await players_collection.find_one({"$or": [
                {"player_data._id": uid, "$or": [
                    {"mentor.teacher_id": {"$gt": 0}},
                    {"mentor.students": {"$elemMatch": {"player_id": {"$gt": 0}, "is_graduate": {"$ne": True}}}},
                ]},
                students_to_detach,
                teachers_to_update,
            ]}, {"_id": 1})
            if mentor_link is not None:
                # Online sessions can replace the entire player document on save.
                if not await asyncio.to_thread(_server_ports_are_closed, self._settings):
                    raise_http_error(409, "account.mentor_cleanup_requires_offline")
                try:
                    detached = await players_collection.update_many(students_to_detach, {"$set": {
                        "mentor.teacher_id": 0,
                        "mentor.join_time": 0,
                        "mentor.reach_time": 0,
                        "mentor.send_gift_count": 0,
                    }})
                    if not detached.acknowledged:
                        raise_http_error(503, "account.mentor_cleanup_failed")
                    removed = await players_collection.update_many(teachers_to_update, {
                        "$pull": {"mentor.students": active_student},
                    })
                    if not removed.acknowledged:
                        raise_http_error(503, "account.mentor_cleanup_failed")
                except PyMongoError as error:
                    raise app_error(503, "account.mentor_cleanup_failed") from error

            accounts_result = await accounts_collection.delete_many({"uid": uid})
            if accounts_result.deleted_count <= 0:
                return False

            await players_collection.delete_many({"player_data._id": uid})
            await characters_collection.delete_many({"uid": uid})
            await inventory_collection.delete_many({"uid": uid})
            await stages_collection.delete_many({"uid": uid})
            await boss_inshot_rank_entries_collection.delete_many({"player_id": uid})
            await database["same_color_game_rank_entries"].delete_many({"player_id": uid})
            await database["transfinite_tower_rank_entries"].delete_many({"player_id": uid})
        finally:
            with contextlib.suppress(Exception):
                client.close()

        return True

    async def list_accounts(self, page: int = 1, page_size: int = DEFAULT_LIST_PAGE_SIZE, sort_by: str = "uid", sort_order: str = "asc", keyword: str = "") -> AccountListResponse:
        current_page = max(1, int(page))
        normalized_page_size = DEFAULT_LIST_PAGE_SIZE if page_size <= 0 else min(int(page_size), DEFAULT_LIST_PAGE_SIZE)
        skip = (current_page - 1) * normalized_page_size

        mongo_filter = {}
        if keyword:
            try:
                uid_keyword = int(keyword)
                mongo_filter["$or"] = [
                    {"uid": uid_keyword},
                    {"username": {"$regex": keyword, "$options": "i"}},
                ]
            except ValueError:
                mongo_filter["username"] = {"$regex": keyword, "$options": "i"}

        sort_field = "uid" if sort_by not in ("uid", "username") else sort_by
        sort_direction = -1 if sort_order == "desc" else 1

        client = create_mongo_client(self._settings)

        try:
            collection = client[self._settings.mongo_db][ACCOUNT_COLLECTION_NAME]
            total = await collection.count_documents(mongo_filter)
            cursor = collection.find(mongo_filter, {"uid": 1, "username": 1}).sort(sort_field, sort_direction).skip(skip).limit(normalized_page_size)
            documents = await cursor.to_list(length=normalized_page_size)
        finally:
            with contextlib.suppress(Exception):
                client.close()

        items = [
            AccountRecord(
                id=str(normalized_document.get("_id", "")),
                uid=_parse_account_uid(normalized_document.get("uid")),
                username=str(normalized_document.get("username", "")),
            )
            for document in documents
            for normalized_document in [self._sanitize_account_document(document, fill_defaults=False)]
        ]
        total_pages = math.ceil(total / normalized_page_size) if total > 0 else 0

        return AccountListResponse(
            items=items,
            page=current_page,
            page_size=normalized_page_size,
            total=total,
            total_pages=total_pages,
        )
