import asyncio

from core.db import Database


class FakePool:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    async def fetchrow(self, query, *args):
        self.calls.append((query, args))
        return self.row

    async def execute(self, query, *args):
        self.calls.append((query, args))
        return "INSERT 0 1"


def make_database(pool):
    database = Database.__new__(Database)
    database.pool = pool
    return database


def test_ai_is_enabled_by_default_when_no_user_preference_exists():
    pool = FakePool(row=None)
    database = make_database(pool)

    assert asyncio.run(database.ai_is_disabled_for(123)) is False
    assert pool.calls[0][1] == (123,)


def test_explicit_user_opt_out_disables_ai():
    pool = FakePool(row={"enabled": False})
    database = make_database(pool)

    assert asyncio.run(database.ai_is_disabled_for(123)) is True


def test_explicit_user_opt_in_enables_ai():
    pool = FakePool(row={"enabled": True})
    database = make_database(pool)

    assert asyncio.run(database.ai_is_disabled_for(123)) is False


def test_user_ai_preference_is_saved_with_upsert():
    pool = FakePool()
    database = make_database(pool)

    asyncio.run(database.set_ai_consent(123, False))

    query, args = pool.calls[0]
    assert "INSERT INTO ai_user_consents" in query
    assert "ON CONFLICT(user_id)" in query
    assert args == (123, False)
