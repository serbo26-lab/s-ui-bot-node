"""Interrupted callback persistence cannot return an accepted-but-lost event."""

import asyncio

import aiosqlite
import pytest

from sui_bot.payments.inbox import codec, store
from tests.callback_fixtures import receive
from tests.test_callback_inbox import inbox as inbox
from tests.test_callback_inbox import rows
from tests.test_orders import orders as orders
from tests.test_platega_client import settings as settings


async def test_final_commit_failure_does_not_return_transport_acceptance(inbox, monkeypatch):
    async def fail_commit(connection):
        raise aiosqlite.OperationalError("synthetic commit failure")

    with monkeypatch.context() as failed:
        failed.setattr(aiosqlite.Connection, "commit", fail_commit)
        with pytest.raises(aiosqlite.OperationalError, match="synthetic commit failure"):
            await receive(inbox)
    assert await rows(inbox, "platega_callback_events") == 0
    assert await rows(inbox, "platega_reconciliation_signals") == 0
    assert (await receive(inbox)).duplicate is False


async def test_cancellation_after_inserts_rolls_back_event_and_signal_before_acceptance(
    inbox, monkeypatch
):
    started = asyncio.Event()
    original = store.record

    async def wait_after_insert(*args):
        await original(*args)
        started.set()
        await asyncio.Future()

    with monkeypatch.context() as interrupted:
        interrupted.setattr(store, "record", wait_after_insert)
        task = asyncio.create_task(receive(inbox))
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert await rows(inbox, "platega_callback_events") == 0
    assert await rows(inbox, "platega_reconciliation_signals") == 0
    assert (await receive(inbox)).duplicate is False


@pytest.mark.parametrize("corruption", ["hash", "subject", "merchant", "kind"])
async def test_readback_rejects_corrupted_or_mismatched_event_rows(inbox, corruption):
    result = await receive(inbox)
    async with (
        inbox.database.connect() as connection,
        connection.execute("SELECT * FROM platega_callback_events") as cursor,
    ):
        row = dict(await cursor.fetchone())
    if corruption == "hash":
        row["event_hash"] = "f" * 64
    elif corruption == "kind":
        row["kind"] = "subscription"
    else:
        row[corruption + "_id"] = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeed"
    with pytest.raises(RuntimeError, match="Stored callback event"):
        codec.decode(row)
    assert await inbox.event(result.event.id) == result.event
