import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from bson.int64 import Int64
from pymongo.errors import DuplicateKeyError

from backend.app.services.db_schema_runtime import DatabaseSchemaRuntime
from backend.app.services.player import player_items_service, player_profile_service


@pytest.fixture
def services(monkeypatch):
    collection = SimpleNamespace(find_one=AsyncMock(), insert_one=AsyncMock(), update_one=AsyncMock())

    class Client:
        def __getitem__(self, name):
            return self if name == 'test' else collection

        def close(self):
            pass

    for module in (player_items_service, player_profile_service):
        monkeypatch.setattr(module, 'create_mongo_client', lambda _: Client())
    monkeypatch.setattr(player_items_service, 'get_item_weapon_fashion_map', lambda: {})
    runtime = DatabaseSchemaRuntime()
    settings = SimpleNamespace(mongo_db='test')
    items = player_items_service.PlayerItemsService(settings, runtime)
    return collection, items, player_profile_service.PlayerProfileService(settings, items, runtime)


def test_grant_retries_against_insert_winner_and_preserves_concurrent_count(services):
    collection, items, _ = services
    first = [{'_id': 60, 'Count': Int64(2), 'BuyTimes': 7}]
    latest = [{**first[0], 'Count': Int64(12)}]
    collection.find_one.side_effect = [None, {'_id': 'bag', 'items': first}, {'_id': 'bag', 'items': latest}]
    collection.insert_one.side_effect = DuplicateKeyError('uid already exists')
    collection.update_one.side_effect = [SimpleNamespace(matched_count=0), SimpleNamespace(matched_count=1)]

    assert asyncio.run(items.add_inventory_items(42, [
        {'item_id': 60, 'quantity': 3}, {'item_id': 61, 'quantity': 4},
    ])) == {'added_count': 2, 'created_count': 1, 'updated_count': 1}

    assert collection.insert_one.await_count == 1
    for call, snapshot, count in zip(collection.update_one.await_args_list, (first, latest), (5, 15), strict=True):
        query, update = call.args
        assert query == {'_id': 'bag', 'items': snapshot}
        updated, added = update['$set']['items']
        assert updated == {'_id': 60, 'Count': count, 'BuyTimes': 7}
        assert (added['_id'], added['Count']) == (61, 4)
    assert first[0]['Count'] == 2 and latest[0]['Count'] == 12


def test_grant_respects_limit_on_insert_winner(services):
    collection, items, _ = services
    collection.find_one.side_effect = [None, {'_id': 'bag', 'items': [{'_id': 60, 'Count': 999998}]}]
    collection.insert_one.side_effect = DuplicateKeyError('uid already exists')
    with pytest.raises(player_items_service.InventoryGrantLimitError) as error:
        asyncio.run(items.add_inventory_items(42, [{'item_id': 60, 'quantity': 2}]))
    assert error.value.max_count == 999999
    collection.update_one.assert_not_awaited()


def test_grant_rechecks_limit_after_concurrent_increment(services):
    collection, items, _ = services
    collection.find_one.side_effect = [
        {'_id': 'bag', 'items': [{'_id': 60, 'Count': 999998}]},
        {'_id': 'bag', 'items': [{'_id': 60, 'Count': 999999}]},
    ]
    collection.update_one.return_value = SimpleNamespace(matched_count=0)
    with pytest.raises(player_items_service.InventoryGrantLimitError):
        asyncio.run(items.add_inventory_items(42, [{'item_id': 60, 'quantity': 1}]))
    collection.update_one.assert_awaited_once()
    query, _ = collection.update_one.await_args.args
    assert query['$and'][0]['items']['$not']['$elemMatch'] == {'_id': 60, 'Count': {'$gt': 999998}}


@pytest.mark.parametrize('has_item', [False, True])
def test_profile_updates_insert_winner_without_duplicating_items(services, has_item):
    collection, _, profile = services
    collection.find_one.side_effect = [None, {'_id': 'bag', 'items': []}]
    collection.insert_one.side_effect = DuplicateKeyError('uid already exists')
    collection.update_one.side_effect = [SimpleNamespace(matched_count=int(has_item)), SimpleNamespace(matched_count=1)]

    assert asyncio.run(profile.update_player_profile_item_quantity(42, 60, 9))
    assert collection.insert_one.await_count == 1
    assert collection.update_one.await_count == (1 if has_item else 2)
    query, update = collection.update_one.await_args.args
    assert query == {'_id': 'bag', 'uid': Int64(42), 'items._id': 60 if has_item else {'$ne': 60}}
    if has_item:
        assert update == {'$set': {'items.$.Count': Int64(9)}}
    else:
        assert update['$push']['items']['_id'] == 60
        assert update['$push']['items']['Count'] == 9


def test_duplicate_key_without_inventory_for_uid_is_not_hidden(services):
    collection, items, _ = services
    collection.find_one.return_value = None
    collection.insert_one.side_effect = DuplicateKeyError('different unique key')
    with pytest.raises(DuplicateKeyError, match='different unique key'):
        asyncio.run(items.add_inventory_items(42, [{'item_id': 60, 'quantity': 2}]))
    collection.update_one.assert_not_awaited()
