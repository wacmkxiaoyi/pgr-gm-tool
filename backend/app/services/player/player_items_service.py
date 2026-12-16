from __future__ import annotations

import contextlib
from copy import deepcopy
import math
import time
from typing import Literal
from typing import Any

from bson.int64 import Int64

from backend.app.config import Settings
from backend.app.db import create_mongo_client
from backend.app.db.models import InventoryItemRecord, InventoryListResponse
from backend.app.db.models.player_items import INVENTORY_COLLECTION_NAME, INVENTORY_ITEMS_SCHEMA_PATH, INVENTORY_ITEM_SCHEMA_PATH
from backend.app.services.db_schema_runtime import DatabaseSchemaRuntime, CompiledCollectionSchema
from backend.app.services.constants import DEFAULT_LIST_PAGE_SIZE
from backend.app.services.player.inventory_batches import (
    BATCH_FIELD, INVENTORY_SNAPSHOT, active_batches, batch_snapshot_query, write_batches,
)
from backend.app.services.player.inventory_creation import insert_inventory_or_read_winner
from backend.app.services.player.player_items import (
    get_item_batch_durations, get_item_max_count, get_item_name_map, get_item_weapon_fashion_map,
)
from backend.app.services.player.utils import normalize_search_keyword, parse_optional_int


EXCLUDED_ITEM_ID_MIN = 1
EXCLUDED_ITEM_ID_MAX = 18
InventorySortField = Literal["item_id", "name", "quantity"]
InventorySortOrder = Literal["asc", "desc"]


class InventoryGrantLimitError(ValueError):
    def __init__(self, item_id: int, max_count: int) -> None:
        self.item_id = item_id
        self.max_count = max_count
        super().__init__(f"Item {item_id} would exceed its inventory limit of {max_count}")


def _is_item_id_protected(item_id: int) -> bool:
    return EXCLUDED_ITEM_ID_MIN <= item_id <= EXCLUDED_ITEM_ID_MAX


def _usable_quantity(row, item_id, batch_map, durations, now) -> int | None:
    duration = durations.get(item_id)
    if duration is None:
        return parse_optional_int(row.get("Count"))
    return sum(active_batches(row, batch_map.get(str(item_id)), now, duration).values())


def _inventory_sort_key(item: InventoryItemRecord, item_name_map: dict[int, str], sort_by: InventorySortField) -> tuple[Any, int]:
    if sort_by == "quantity":
        return item.quantity, item.item_id

    if sort_by == "name":
        return str(item_name_map.get(item.item_id, "")).strip().lower(), item.item_id

    return item.item_id, item.item_id


class PlayerItemsService:
    def __init__(self, settings: Settings, schema_runtime: DatabaseSchemaRuntime) -> None:
        self._settings = settings
        self._schema_runtime = schema_runtime
        self._collection_schema = schema_runtime.get_collection_schema(INVENTORY_COLLECTION_NAME)

    def _get_inventory_schema(self) -> CompiledCollectionSchema:
        if self._collection_schema is None:
            raise RuntimeError(f"Missing schema for collection: {INVENTORY_COLLECTION_NAME}")
        return self._collection_schema

    def _sanitize_raw_items(self, raw_items: Any) -> list[dict[str, Any]]:
        sanitized = self._get_inventory_schema().sanitize_read(raw_items, INVENTORY_ITEMS_SCHEMA_PATH)
        return [item for item in sanitized if isinstance(item, dict)] if isinstance(sanitized, list) else []

    def sanitize_inventory_items(self, raw_items: Any) -> list[dict[str, Any]]:
        return self._sanitize_raw_items(raw_items)

    def _materialize_inventory_update_fields(self, update_fields: dict[str, Any]) -> dict[str, Any]:
        return self._get_inventory_schema().materialize_update_fields(update_fields)

    def _sanitize_inventory_document(self, document: Any) -> dict[str, Any]:
        sanitized = self._get_inventory_schema().sanitize_document(document)
        return sanitized if isinstance(sanitized, dict) else {}

    def inventory_item_template(self, item_id: int, quantity: int) -> dict[str, Any]:
        now = int(time.time())
        item_document = self._get_inventory_schema().materialize_write({
            "_id": item_id,
            "Count": Int64(quantity),
            "BuyTimes": 0,
            "TotalBuyTimes": 0,
            "LastBuyTime": Int64(0),
            "RefreshTime": Int64(0),
            "CreateTime": Int64(now),
        }, INVENTORY_ITEM_SCHEMA_PATH)

        if not isinstance(item_document, dict):
            raise RuntimeError("Failed to materialize inventory item schema")

        if "Count" in item_document:
            item_document["Count"] = Int64(quantity)
        for time_field in ("LastBuyTime", "RefreshTime", "CreateTime"):
            if time_field not in item_document:
                continue
            item_document[time_field] = Int64(now if time_field == "CreateTime" else 0)

        return item_document

    async def list_inventory_items(
        self,
        uid: int,
        page: int = 1,
        page_size: int = DEFAULT_LIST_PAGE_SIZE,
        keyword: str | None = None,
        sort_by: InventorySortField = "item_id",
        sort_order: InventorySortOrder = "asc",
    ) -> InventoryListResponse:
        current_page = max(1, int(page))
        normalized_page_size = DEFAULT_LIST_PAGE_SIZE if page_size <= 0 else min(int(page_size), DEFAULT_LIST_PAGE_SIZE)
        normalized_keyword = normalize_search_keyword(keyword)
        durations = get_item_batch_durations()
        client = create_mongo_client(self._settings)

        try:
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            document = await collection.find_one(
                {"uid": Int64(uid)},
                INVENTORY_SNAPSHOT,
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()

        raw_items = self._sanitize_raw_items(document.get("items") if isinstance(document, dict) else [])
        batch_map = (document.get(BATCH_FIELD) or {}) if isinstance(document, dict) else {}
        now = int(time.time())
        item_name_map = get_item_name_map()
        normalized_items: list[InventoryItemRecord] = []
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                continue

            item_id = parse_optional_int(raw_item.get("_id"))
            if item_id is None or _is_item_id_protected(item_id):
                continue
            quantity = _usable_quantity(raw_item, item_id, batch_map, durations, now)
            if quantity is None:
                continue

            if normalized_keyword:
                item_name = str(item_name_map.get(item_id, "")).strip().lower()
                if normalized_keyword not in item_name:
                    continue

            normalized_items.append(InventoryItemRecord(item_id=item_id, quantity=quantity))

        normalized_items.sort(
            key=lambda item: _inventory_sort_key(item, item_name_map, sort_by),
            reverse=sort_order == "desc",
        )

        total = len(normalized_items)
        total_pages = math.ceil(total / normalized_page_size) if total > 0 else 0
        start = (current_page - 1) * normalized_page_size
        end = start + normalized_page_size

        return InventoryListResponse(
            items=normalized_items[start:end],
            page=current_page,
            page_size=normalized_page_size,
            total=total,
            total_pages=total_pages,
        )

    async def delete_inventory_item(self, uid: int, item_id: int) -> bool:
        if _is_item_id_protected(item_id):
            return False

        client = create_mongo_client(self._settings)
        try:
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            result = await collection.update_one(
                {"uid": Int64(uid), "items._id": item_id},
                {"$pull": {"items": {"_id": item_id}}, "$unset": {f"{BATCH_FIELD}.{item_id}": ""}},
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()

        return result.modified_count > 0

    async def clear_inventory_items_by_keyword(self, uid: int, keyword: str) -> int:
        normalized_keyword = normalize_search_keyword(keyword)
        client = create_mongo_client(self._settings)

        try:
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            document = await collection.find_one(
                {"uid": Int64(uid)},
                {"items": 1},
            )

            raw_items = self._sanitize_raw_items(document.get("items") if isinstance(document, dict) else [])
            item_name_map = get_item_name_map()
            deletable_item_ids: list[int] = []
            for raw_item in raw_items:
                if not isinstance(raw_item, dict):
                    continue

                item_id = parse_optional_int(raw_item.get("_id"))
                if item_id is None or _is_item_id_protected(item_id):
                    continue

                item_name = str(item_name_map.get(item_id, "")).strip().lower()
                if not normalized_keyword or normalized_keyword in item_name:
                    deletable_item_ids.append(item_id)

            if not deletable_item_ids:
                return 0

            result = await collection.update_one(
                {"uid": Int64(uid)},
                {
                    "$pull": {"items": {"_id": {"$in": deletable_item_ids}}},
                    "$unset": {f"{BATCH_FIELD}.{item_id}": "" for item_id in deletable_item_ids},
                },
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()

        if result.modified_count <= 0:
            return 0

        return len(deletable_item_ids)

    async def update_inventory_item_quantity(self, uid: int, item_id: int, quantity: int) -> bool:
        if _is_item_id_protected(item_id):
            return False
        max_count = get_item_max_count(item_id)
        if quantity > max_count:
            raise InventoryGrantLimitError(item_id, max_count)

        client = create_mongo_client(self._settings)
        try:
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            duration = get_item_batch_durations().get(item_id)
            if duration is not None:
                return await self._set_batch_quantity(collection, uid, item_id, quantity, duration)
            result = await collection.update_one(
                {"uid": Int64(uid), "items._id": item_id},
                {"$set": {"items.$.Count": Int64(quantity)}},
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()

        return result.modified_count > 0

    async def _set_batch_quantity(self, collection, uid, item_id, quantity, duration) -> bool:
        for _ in range(3):
            document = await collection.find_one({"uid": Int64(uid)}, INVENTORY_SNAPSHOT)
            if not document:
                return False
            items = deepcopy(document.get("items") or [])
            row = self._rows_by_id(items).get(item_id)
            if row is None:
                return False
            now = int(time.time())
            batch_map = dict(document.get(BATCH_FIELD) or {})
            batches = active_batches(row, batch_map.get(str(item_id)), now, duration)
            write_batches(batch_map, item_id, batches, quantity, now, duration)
            row["Count"] = Int64(quantity)
            result = await collection.update_one(batch_snapshot_query(document), {
                "$set": {"items": items, BATCH_FIELD: batch_map},
            })
            if result.matched_count:
                return True
        raise RuntimeError("Inventory changed during quantity update; retry the inventory update")

    async def add_inventory_items(self, uid: int, items: list[dict[str, int]]) -> dict[str, int]:
        fashion_map = get_item_weapon_fashion_map()
        tickets = [item for item in items if item["item_id"] in fashion_map]
        inventory_items = [item for item in items if item["item_id"] not in fashion_map]
        quantities: dict[int, int] = {}
        for item in inventory_items:
            item_id = int(item["item_id"])
            quantities[item_id] = quantities.get(item_id, 0) + int(item["quantity"])
        max_counts = {item_id: get_item_max_count(item_id) for item_id in quantities}
        durations = {item_id: duration for item_id, duration in get_item_batch_durations().items()
                     if item_id in quantities}
        projection = INVENTORY_SNAPSHOT if durations else {"items": 1}
        for item_id, quantity in quantities.items():
            if quantity > max_counts[item_id]:
                raise InventoryGrantLimitError(item_id, max_counts[item_id])
        created_count = 0
        updated_count = 0
        client = create_mongo_client(self._settings)
        try:
            if tickets:
                characters = client[self._settings.mongo_db]["characters"]
                for item in tickets:
                    if item["quantity"] <= 0:
                        continue
                    fashion_id = fashion_map[item["item_id"]]
                    # Target just this unlock, preserving equipped characters and future fields.
                    result = await characters.update_one(
                        {"uid": Int64(uid), "weaponFashions._id": fashion_id},
                        {"$set": {"weaponFashions.$.ExpireTime": Int64(0)}},
                    )
                    if result.matched_count:
                        updated_count += int(result.modified_count > 0)
                        continue
                    result = await characters.update_one(
                        {"uid": Int64(uid), "weaponFashions._id": {"$ne": fashion_id}},
                        {"$push": {"weaponFashions": {
                            "_id": fashion_id, "ExpireTime": Int64(0), "UseCharacterList": [],
                        }}},
                    )
                    if not result.matched_count:
                        raise RuntimeError("Character document missing or weapon fashion changed; retry the grant")
                    created_count += int(result.modified_count > 0)
            if not inventory_items:
                return {"added_count": len(items), "created_count": created_count, "updated_count": updated_count}
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            document = await collection.find_one(
                {"uid": Int64(uid)},
                projection,
            )

            # Retry only writes that MongoDB confirms did not apply. Never retry
            # the preceding weapon-fashion grants as part of inventory recovery.
            for _ in range(3):
                if document is None:
                    fields = self._batch_grant_fields({}, quantities, durations, max_counts) if durations else {
                        "items": [self.inventory_item_template(item_id, quantity) for item_id, quantity in quantities.items()]
                    }
                    inventory = self._sanitize_inventory_document({"uid": Int64(uid), **fields})
                    # Keep ordinary inventories sparse; 4.9 also has no batch map.
                    if not durations:
                        inventory.pop(BATCH_FIELD, None)
                    document = await insert_inventory_or_read_winner(collection, inventory, projection)
                    if document is None:
                        created_count += len(quantities)
                        updated_count += len(inventory_items) - len(quantities)
                        break

                if durations:
                    fields = self._batch_grant_fields(document, quantities, durations, max_counts)
                    existing_ids = self._rows_by_id(document.get("items") or [])
                    new_count = len(quantities.keys() - existing_ids)
                    result = await collection.update_one(batch_snapshot_query(document), {"$set": fields})
                    if result.matched_count:
                        created_count += new_count
                        updated_count += len(inventory_items) - new_count
                        break
                    document = await collection.find_one({"uid": Int64(uid)}, projection)
                    continue

                raw_items = document.get("items")
                existing_ids = set()
                for row in raw_items if isinstance(raw_items, list) else []:
                    if not isinstance(row, dict) or (item_id := parse_optional_int(row.get("_id"))) not in quantities:
                        continue
                    existing_ids.add(item_id)
                    if (parse_optional_int(row.get("Count")) or 0) + quantities[item_id] > max_counts[item_id]:
                        raise InventoryGrantLimitError(item_id, max_counts[item_id])
                increments = {item_id: Int64(quantity) for item_id, quantity in quantities.items() if item_id in existing_ids}
                new_ids = [item_id for item_id in quantities if item_id not in existing_ids]
                new_items = [self.inventory_item_template(item_id, quantities[item_id]) for item_id in new_ids]
                query = {"_id": document["_id"]}
                filters = None
                if increments and new_items:
                    # MongoDB cannot $inc array elements and $push to the same
                    # array in one update. Match the snapshot before replacing it.
                    query["items"] = raw_items
                    updated_items = deepcopy(raw_items)
                    for row in updated_items:
                        if isinstance(row, dict) and (item_id := parse_optional_int(row.get("_id"))) in increments:
                            row["Count"] = Int64((parse_optional_int(row.get("Count")) or 0) + increments[item_id])
                    update = {"$set": {"items": updated_items + new_items}}
                elif increments:
                    query["$and"] = [
                        {"items": {"$elemMatch": {"_id": item_id}, "$not": {"$elemMatch": {
                            "_id": item_id, "Count": {"$gt": max_counts[item_id] - quantity},
                        }}}} for item_id, quantity in increments.items()
                    ]
                    update = {"$inc": {f"items.$[item_{item_id}].Count": quantity for item_id, quantity in increments.items()}}
                    filters = [{f"item_{item_id}._id": item_id} for item_id in increments]
                else:
                    query["items._id"] = {"$nin": new_ids}
                    update = {"$push": {"items": {"$each": new_items}}}
                result = await collection.update_one(
                    query, update, array_filters=filters,
                )
                if result.matched_count:
                    created_count += len(new_ids)
                    updated_count += len(inventory_items) - len(new_ids)
                    break
                document = await collection.find_one({"uid": Int64(uid)}, projection)
            else:
                raise RuntimeError("Inventory changed during grant; retry the inventory update")
        finally:
            with contextlib.suppress(Exception):
                client.close()

        return {
            "added_count": len(items),
            "created_count": created_count,
            "updated_count": updated_count,
        }

    @staticmethod
    def _rows_by_id(rows):
        result = {}
        for row in rows:
            if isinstance(row, dict) and (item_id := parse_optional_int(row.get("_id"))) is not None:
                result.setdefault(item_id, row)
        return result

    def _batch_grant_fields(self, document, quantities, durations, max_counts):
        now = int(time.time())
        rows = deepcopy(document.get("items") or [])
        existing = self._rows_by_id(rows)
        batch_map = dict(document.get(BATCH_FIELD) or {})
        for item_id, increment in quantities.items():
            row = existing.get(item_id)
            duration = durations.get(item_id)
            if duration is not None:
                batches = active_batches(row, batch_map.get(str(item_id)), now, duration)
                current = sum(batches.values())
            else:
                current = row.get("Count", 0) if row is not None else 0
            quantity = current + increment
            if quantity > max_counts[item_id]:
                raise InventoryGrantLimitError(item_id, max_counts[item_id])
            if duration is not None:
                write_batches(batch_map, item_id, batches, quantity, now, duration)
            if row is None:
                rows.append(self.inventory_item_template(item_id, quantity))
            else:
                row["Count"] = Int64(quantity)
        return {"items": rows, BATCH_FIELD: batch_map}

    async def get_inventory_quantities(self, uid: int) -> dict[int, int]:
        client = create_mongo_client(self._settings)
        try:
            collection = client[self._settings.mongo_db][INVENTORY_COLLECTION_NAME]
            document = await collection.find_one(
                {"uid": Int64(uid)},
                INVENTORY_SNAPSHOT,
            )
        finally:
            with contextlib.suppress(Exception):
                client.close()

        raw_items = self._sanitize_raw_items(document.get("items") if isinstance(document, dict) else [])
        batch_map = (document.get(BATCH_FIELD) or {}) if isinstance(document, dict) else {}
        durations = get_item_batch_durations()
        now = int(time.time())
        quantities: dict[int, int] = {}
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                continue

            item_id = parse_optional_int(raw_item.get("_id"))
            if item_id is None:
                continue
            quantity = _usable_quantity(raw_item, item_id, batch_map, durations, now)
            if quantity is not None:
                quantities[item_id] = quantity

        return quantities
