"""Real bot SQLite verifies observed counts and the boundary of known coverage."""

import asyncio
from datetime import timedelta
from zoneinfo import ZoneInfo

import pytest

from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event, MonitoringUnavailable, Period
from sui_bot.monitoring.repository import Monitoring
from sui_bot.monitoring.schema import SCHEMA
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.users.availability import KnownUsers, record
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_catalog_drafts import NOW


@pytest.fixture
async def registry(tmp_path):
    database = Database(tmp_path / "monitoring.sqlite")
    await migrate(database)
    async with database.transaction() as connection:
        for statement in SCHEMA:
            await connection.execute(statement)
    customers = CustomerRepository(database)
    for actor, days in ((100, 1), (101, 0), (102, 10), (103, 20), (999, 0)):
        await customers.observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Example"),
            NOW - timedelta(days=days),
        )
    await customers.observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Example"), NOW
    )
    async with database.transaction() as connection:
        await record(connection, 102, reachable=False, at=NOW)
        await connection.execute("UPDATE customers SET first_seen_at=NULL WHERE telegram_id=103")
    return database


async def report(database, period=Period.TODAY):
    return await Monitoring(database, (999,)).read(
        period, now=NOW, timezone=ZoneInfo("Europe/Moscow")
    )


async def test_user_metrics_reuse_registry_and_unreachable_predicate_and_exclude_admins(registry):
    today, all_time = await report(registry), await report(registry, Period.ALL)
    assert today.users.total == all_time.users.total == 4
    assert today.users.unreachable == all_time.users.unreachable == 1
    assert today.users.new == 1 and today.users.active == 2
    assert all_time.users.new is all_time.users.active is None
    assert today.users.unknown_first_seen == 1
    known = await KnownUsers(registry).read()
    assert (
        sum(value.unreachable for value in known if value.telegram_id != 999)
        == today.users.unreachable
    )


async def test_idempotent_observation_counts_events_not_unique_users_and_survives_reopen(registry):
    observations = Observations(registry)
    await observations.activate((Event.START,), now=NOW - timedelta(days=1))
    results = await asyncio.gather(
        *(observations.record(Event.START, 100, 1, now=NOW) for _ in range(2))
    )
    assert sorted(results) == [False, True]
    await observations.record(Event.START, 100, 2, now=NOW)
    await observations.record(Event.START, 999, 3, now=NOW)
    snapshot = await report(Database(registry.path))
    counts = dict(snapshot.events)
    assert counts[Event.START].value == 2 and not counts[Event.START].partial
    assert counts[Event.FAQ].value is None and counts[Event.FAQ].partial
    assert snapshot.money.payments == snapshot.money.order_minor == 0


async def test_missing_source_is_not_zero_and_partial_history_remains_explicit(registry):
    observations = Observations(registry)
    with pytest.raises(MonitoringUnavailable):
        await observations.record(Event.FAQ, 100, 1, now=NOW)
    await observations.activate((Event.FAQ,), now=NOW)
    await observations.activate((Event.FAQ,), now=NOW - timedelta(days=30))
    value = dict((await report(registry)).events)[Event.FAQ]
    assert value.value == 0 and value.partial and value.since == NOW
    assert dict((await report(registry, Period.ALL)).events)[Event.FAQ].partial


async def test_future_activation_does_not_claim_available_observations(registry):
    await Observations(registry).activate((Event.MENU,), now=NOW + timedelta(days=1))
    value = dict((await report(registry)).events)[Event.MENU]
    assert value.value is None and value.partial


@pytest.mark.parametrize("actor,update", [(100, -1), (100, True), (True, 1)])
async def test_invalid_identity_never_enters_the_counter(registry, actor, update):
    observations = Observations(registry)
    await observations.activate((Event.START,), now=NOW)
    with pytest.raises(ValueError):
        await observations.record(Event.START, actor, update, now=NOW)
    assert dict((await report(registry)).events)[Event.START].value == 0


async def test_data_source_failure_is_unavailable_instead_of_an_empty_report(registry):
    async with registry.transaction() as connection:
        await connection.execute("DROP TABLE monitoring_events")
    with pytest.raises(MonitoringUnavailable):
        await report(registry)
