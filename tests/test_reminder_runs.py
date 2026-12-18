"""Run requests and leases remain durable without repeating stale confirmations."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.reminders.outgoing import NoticeUnavailable
from sui_bot.reminders.runs import ReminderRuns
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.trial_fixtures import NOW


@pytest.fixture
async def runs(tmp_path):
    database = Database(tmp_path / "runs.sqlite")
    await migrate(database)
    return ReminderRuns(database)


async def confirmation(runs):
    navigation = NavigationRepository(runs.database)
    view = await navigation.create(
        100,
        100,
        ViewState(route="admin.reminders.send", actions={"send": {}}),
        now=NOW,
        requires_admin=True,
        administrator=True,
    )
    await navigation.bind(view.token, 100, 100, 10, now=NOW, administrator=True)
    return await navigation.origin(view.token, 100, 100, now=NOW, administrator=True)


async def test_manual_repeated_confirmation_and_scheduled_slot_are_independently_deduplicated(runs):
    view = await confirmation(runs)
    first = await runs.manual(view, now=NOW)
    assert await runs.manual(view, now=NOW) == first
    scheduled = await runs.automatic(now=NOW)
    assert await runs.automatic(now=NOW) == scheduled
    assert scheduled != first
    assert (await runs.claim(now=NOW)).id == first


async def test_concurrent_claims_only_return_one_owner(runs):
    await runs.automatic(now=NOW)
    claimed = await asyncio.gather(runs.claim(now=NOW), runs.claim(now=NOW))
    assert sum(value is not None for value in claimed) == 1


async def test_expired_run_is_interrupted_and_old_lease_cannot_commit_results(runs):
    await runs.automatic(now=NOW)
    old = await runs.claim(now=NOW)
    later = NOW + timedelta(minutes=5)
    newer_id = await runs.automatic(now=later)
    newer = await runs.claim(now=later)
    assert newer.id == newer_id
    with pytest.raises(NoticeUnavailable):
        await runs.finish(old, now=later)
    with pytest.raises(NoticeUnavailable):
        await runs.progress(old, 0, 0, now=later)
    await runs.progress(newer, 3, 1, now=later)
    await runs.finish(newer, now=later)
    assert await runs.claim(now=later) is None


async def test_retired_confirmation_cannot_request_a_run(runs):
    view = await confirmation(runs)
    replacement = await NavigationRepository(runs.database).create(
        100,
        100,
        ViewState(route="admin.home", actions={}),
        now=NOW,
        requires_admin=True,
        administrator=True,
    )
    await NavigationRepository(runs.database).bind(
        replacement.token, 100, 100, 10, now=NOW, administrator=True
    )
    with pytest.raises(NavigationUnavailable):
        await runs.manual(view, now=NOW)


async def test_active_progress_renews_only_the_current_unexpired_pass(runs):
    await runs.automatic(now=NOW)
    owner = await runs.claim(now=NOW)
    await runs.progress(owner, 1, 0, now=NOW + timedelta(minutes=4))
    await runs.automatic(now=NOW + timedelta(minutes=6))
    assert await runs.claim(now=NOW + timedelta(minutes=6)) is None
    await runs.finish(owner, now=NOW + timedelta(minutes=6))
