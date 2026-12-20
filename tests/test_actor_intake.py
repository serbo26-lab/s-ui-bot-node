"""Whole-update serialization covers filters without blocking unrelated actors."""

import asyncio

import pytest
from aiogram.types import CallbackQuery, Chat, Message, User

from sui_bot.storage.database import Database
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.serialization import ActorIntake
from tests.support.telegram_app import NOW, OWNER


async def test_nested_holds_are_task_scoped_and_do_not_release_the_outer_lock():
    locks = ActorLocks()
    queued, entered = asyncio.Event(), asyncio.Event()

    async def child():
        queued.set()
        async with locks.hold(1):
            entered.set()

    async with locks.hold(1):
        async with locks.hold(1):
            task = asyncio.create_task(child())
            await queued.wait()
            assert not entered.is_set()
        assert not entered.is_set()
    await task
    assert entered.is_set()
    assert not locks._entries


async def test_error_in_nested_hold_releases_every_owner_and_waiter_reference():
    locks = ActorLocks()

    async def fail_in_nested_holds():
        async with locks.hold(1), locks.hold(1):
            raise RuntimeError("injected")

    with pytest.raises(RuntimeError, match="injected"):
        await fail_in_nested_holds()
    assert not locks._entries
    async with locks.hold(1):
        pass
    assert not locks._entries


def message(actor=OWNER):
    return Message(
        message_id=100,
        date=NOW,
        chat=Chat(id=actor.id, type="private"),
        from_user=actor,
        text="test",
    )


async def test_callback_and_message_share_intake_lock_but_another_actor_is_independent(tmp_path):
    locks = ActorLocks()
    intake = ActorIntake(locks, lambda actor: True, Database(tmp_path / "intake.sqlite"))
    started, release = asyncio.Event(), asyncio.Event()
    trace = []

    async def handler(event, data):
        if isinstance(event, CallbackQuery):
            async with locks.hold(1):
                started.set()
                await release.wait()
                trace.append("callback")
        else:
            trace.append(event.from_user.id)
        return "handled"

    query = CallbackQuery(id="test", from_user=OWNER, chat_instance="test", message=message())
    first = asyncio.create_task(intake(handler, query, {}))
    await started.wait()
    second = asyncio.create_task(intake(handler, message(), {}))
    other = User(id=2, is_bot=False, first_name="Other")
    assert await intake(handler, message(other), {}) == "handled"
    assert trace == [2]
    release.set()
    assert await first == "handled"
    assert await second == "handled"
    assert trace == [2, "callback", 1]
    assert not locks._entries


async def test_non_private_or_disallowed_events_continue_without_actor_lock(tmp_path):
    locks = ActorLocks()
    intake = ActorIntake(locks, lambda actor: False, Database(tmp_path / "intake.sqlite"))

    async def handler(event, data):
        assert not locks._entries
        return data["result"]

    assert (
        await intake(handler, message(), {"result": "allowed-next-handler"})
        == "allowed-next-handler"
    )
    assert await intake(handler, Chat(id=-1, type="group"), {"result": "other"}) == "other"
