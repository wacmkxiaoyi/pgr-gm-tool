from pymongo.errors import DuplicateKeyError


async def insert_inventory_or_read_winner(collection, inventory, projection=None):
    """Return the competing inventory after a failed insert, or None on success."""
    try:
        result = await collection.insert_one(inventory)
    except DuplicateKeyError:
        winner = await collection.find_one({'uid': inventory['uid']}, projection or {'items': 1})
        if not isinstance(winner, dict):
            raise
        return winner
    if result.inserted_id is None:
        raise RuntimeError('Failed to create inventory document')
    return None
