from __future__ import annotations

from typing import TypedDict

from backend.app.utils.resource_language import language_cache as lru_cache

from backend.app.services.player.constants import ITEM_TSV_PATH
from backend.app.services.player.utils import extract_int_list, parse_int
from backend.app.utils.tsv_reader import TSVReader


# AscNet.Common.ItemType.WeaponFashion
WEAPON_FASHION_ITEM_TYPE = 1 << 5
MONEY_ITEM_TYPE = 3
DEFAULT_ITEM_MAX_COUNT = 999
MONEY_ITEM_MAX_COUNT = 999_999_999


class ItemEntry(TypedDict):
    name: str
    max_count: int


@lru_cache(maxsize=1)
def get_item_entries_map() -> dict[int, ItemEntry]:
    result: dict[int, ItemEntry] = {}
    for row in TSVReader(ITEM_TSV_PATH, typed=True).data:
        item_id = parse_int(row.get("Id"))
        if item_id is None:
            continue
        max_count = parse_int(row.get("MaxCount"))
        if parse_int(row.get("ItemType")) == MONEY_ITEM_TYPE:
            max_count = min(max_count if max_count is not None else MONEY_ITEM_MAX_COUNT, MONEY_ITEM_MAX_COUNT)
        elif max_count is None or max_count <= 0:
            max_count = DEFAULT_ITEM_MAX_COUNT
        result[item_id] = {"name": str(row.get("Name") or "").strip(), "max_count": max_count}
    return result


def get_item_max_count(item_id: int) -> int:
    entry = get_item_entries_map().get(item_id)
    return entry["max_count"] if entry is not None else DEFAULT_ITEM_MAX_COUNT


@lru_cache(maxsize=1)
def get_item_batch_durations() -> dict[int, int]:
    durations = {}
    for row in TSVReader(ITEM_TSV_PATH, typed=True).data:
        item_id = parse_int(row.get("Id"))
        duration = parse_int(row.get("Duration"))
        if item_id is not None and duration and duration > 0 and parse_int(row.get("TimelinessType")) == 3:
            durations[item_id] = duration
    return durations


@lru_cache(maxsize=1)
def get_item_name_map() -> dict[int, str]:
    return {item_id: entry["name"] for item_id, entry in get_item_entries_map().items() if entry["name"]}


@lru_cache(maxsize=1)
def get_item_weapon_fashion_map() -> dict[int, int]:
    """WeaponFashion tickets map to the first SubTypeParams entry, not the item ID."""
    result = {}
    for row in TSVReader(ITEM_TSV_PATH, typed=True).data:
        params = extract_int_list(row, ["SubTypeParams"])
        if parse_int(row.get("ItemType")) == WEAPON_FASHION_ITEM_TYPE and params and params[0] > 0:
            result[int(row["Id"])] = params[0]
    return result
