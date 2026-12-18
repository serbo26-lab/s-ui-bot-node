"""Administrative commands are durable, race safe and independent of native access."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from sui_bot.restrictions.models import RestrictionConflict, RestrictionUnavailable
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository

NOW = datetime(2033, 5, 6, tzinfo=UTC)


@pytest.fixture
async def restrictions(tmp_path):
    database = Database(tmp_path / "bot.sqlite")
    await migrate(database)
    users = CustomerRepository(database)
    for actor in (100, 200):
        await users.observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Invented user"), NOW
        )
    return Restrictions(database, lambda actor: actor == 100)


async def block(restrictions, *, command=None, **changes):
    return await restrictions.change(
        100,
        200,
        True,
        "Repeated misuse",
        command_id=command or uuid4().hex,
        expected_revision=0,
        now=NOW,
        **changes,
    )


async def test_block_and_unblock_keep_reason_actor_and_history(restrictions):
    before = await restrictions.read(200)
    assert not before.blocked
    assert before.revision == 0
    blocked = await block(restrictions)
    assert blocked.blocked
    assert blocked.reason == "Repeated misuse"
    assert blocked.actor_id == 100
    assert (await restrictions.read(200)).revision == blocked.revision
    released = await restrictions.change(
        100,
        200,
        False,
        "Resolved",
        expected_revision=blocked.revision,
        command_id=uuid4().hex,
        now=NOW + timedelta(hours=1),
    )
    assert not (await restrictions.read(200)).blocked
    assert await restrictions.history(100, 200) == (released, blocked)


async def test_same_command_receipt_survives_restart_and_later_unblock(restrictions):
    command = uuid4().hex
    original = await block(restrictions, command=command)
    await restrictions.change(
        100,
        200,
        False,
        "Resolved",
        expected_revision=original.revision,
        command_id=uuid4().hex,
        now=NOW + timedelta(hours=1),
    )
    restarted = Restrictions(restrictions.database, restrictions.administrator)
    assert await block(restarted, command=command) == original
    assert not (await restarted.read(200)).blocked
    assert len(await restarted.history(100, 200)) == 2


async def test_two_parallel_profile_commands_cannot_both_change_same_revision(restrictions):
    results = await asyncio.gather(block(restrictions), block(restrictions), return_exceptions=True)
    assert sum(isinstance(item, RestrictionConflict) for item in results) == 1
    assert len(await restrictions.history(100, 200)) == 1


async def test_reusing_command_for_different_target_state_is_a_conflict(restrictions):
    command = uuid4().hex
    original = await block(restrictions, command=command)
    with pytest.raises(RestrictionConflict):
        await restrictions.change(
            100,
            200,
            False,
            "Resolved",
            expected_revision=original.revision,
            command_id=command,
            now=NOW,
        )
    assert (await restrictions.read(200)).blocked


@pytest.mark.parametrize("actor,target", [(200, 200), (100, 100), (100, 300)])
async def test_unprivileged_unknown_and_administrator_targets_are_rejected(
    restrictions, actor, target
):
    with pytest.raises(RestrictionUnavailable):
        await restrictions.change(
            actor, target, True, "Reason", expected_revision=0, command_id=uuid4().hex, now=NOW
        )
    assert await restrictions.history(100, 200) == ()


async def test_an_existing_block_cannot_restrict_a_new_administrator(restrictions):
    original = await block(restrictions)
    protected = Restrictions(restrictions.database, lambda actor: actor in (100, 200))
    state = await protected.read(200)
    assert state.protected
    assert not state.blocked
    assert state.last == original


@pytest.mark.parametrize("reason", ["", "  \n ", "x" * 2049, "🎈" * 1025])
async def test_block_without_usable_reason_does_not_change_history(restrictions, reason):
    with pytest.raises(ValueError):
        await restrictions.change(
            100, 200, True, reason, expected_revision=0, command_id=uuid4().hex, now=NOW
        )
    assert await restrictions.history(100, 200) == ()


async def test_stale_unblock_cannot_override_newer_block(restrictions):
    original = await block(restrictions)
    with pytest.raises(RestrictionConflict):
        await restrictions.change(
            100, 200, False, "Resolved", expected_revision=0, command_id=uuid4().hex, now=NOW
        )
    assert (await restrictions.read(200)).last == original


async def test_noop_command_is_not_another_history_event(restrictions):
    original = await block(restrictions)
    with pytest.raises(RestrictionConflict):
        await restrictions.change(
            100,
            200,
            True,
            "Another reason",
            expected_revision=original.revision,
            command_id=uuid4().hex,
            now=NOW,
        )
    assert await restrictions.history(100, 200) == (original,)


async def test_only_administrator_can_read_reason_history(restrictions):
    await block(restrictions)
    with pytest.raises(RestrictionUnavailable):
        await restrictions.history(200, 200)


async def test_history_pages_do_not_repeat_newer_events(restrictions):
    revision = 0
    for index in range(19):
        value = await restrictions.change(
            100,
            200,
            index % 2 == 0,
            "Reason",
            expected_revision=revision,
            command_id=uuid4().hex,
            now=NOW + timedelta(seconds=index),
        )
        revision = value.revision
    first = await restrictions.history(100, 200)
    second = await restrictions.history(100, 200, before=first[-1].revision)
    assert len(first) == 16
    assert len(second) == 3
    assert len({item.revision for item in first + second}) == 19
