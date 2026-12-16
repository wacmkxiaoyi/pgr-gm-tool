from collections import Counter

from bson.int64 import Int64


BATCH_FIELD = "item_recycle_batches"
INVENTORY_SNAPSHOT = {"items": 1, BATCH_FIELD: 1}


def batch_snapshot_query(document):
    # A sparse server save can omit either member. Match absence explicitly.
    return {"_id": document["_id"], **{
        key: document.get(key, {"$exists": False}) for key in INVENTORY_SNAPSHOT
    }}


def active_batches(row, stored, now, duration):
    """Normalize an AscNet batch stack, without extending recorded expiry times."""
    count = row.get("Count", 0) if row else 0
    active = Counter()
    if count <= 0:
        return active
    if stored is None:
        expires = (row.get("RefreshTime") or row.get("CreateTime") or now) + duration
        if expires > now:
            active[expires] = count
        return active

    expired = False
    for entry in stored:
        amount = entry.get("RecycleCount", 0)
        if amount <= 0:
            continue
        expires = entry.get("RecycleTime", 0)
        if expires <= now:
            expired = True
        else:
            active[expires] += amount
    # Like the server, only reconcile a count mismatch as an untracked grant
    # if no expired batch was found. Never reissue the expired balance.
    if not expired:
        _resize(active, count, now + duration)
    return active


def _resize(batches, quantity, new_expiry):
    delta = quantity - sum(batches.values())
    if delta > 0:
        batches[new_expiry] += delta
    elif delta < 0:
        remaining = -delta
        for expiry in sorted(batches):
            taken = min(remaining, batches[expiry])
            batches[expiry] -= taken
            remaining -= taken
            if not batches[expiry]:
                del batches[expiry]
            if not remaining:
                break


def write_batches(batch_map, item_id, batches, quantity, now, duration):
    _resize(batches, quantity, now + duration)
    if batches:
        batch_map[str(item_id)] = [
            {"_id": item_id, "RecycleTime": Int64(expires), "RecycleCount": count}
            for expires, count in sorted(batches.items())
        ]
    else:
        batch_map.pop(str(item_id), None)
