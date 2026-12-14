"""Actual SQLite commits callback events and versioned reconciliation signals together."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

import aiosqlite
import pytest

from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.payments.inbox import store
from sui_bot.payments.inbox.models import CallbackConflict
from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.storage.database import Database
from tests.callback_fixtures import encoded_callback as content
from tests.callback_fixtures import receive
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_platega_client import SECRET
from tests.test_platega_client import settings as settings


@pytest.fixture
def inbox(orders, settings):
    return CallbackInbox(orders.database, settings.credentials())


async def rows(inbox, table):
    assert table in {
        "platega_callback_events",
        "platega_reconciliation_signals",
        "payment_receipts",
    }
    async with (
        inbox.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def complete(inbox, selected):
    async with inbox.database.transaction() as connection:
        await store.complete(connection, selected)


async def test_committed_callback_is_recoverable_after_restart_without_recording_money(inbox):
    result = await receive(inbox)
    assert result.duplicate is False
    assert result.event.received_at == NOW
    restarted = CallbackInbox(Database(inbox.database.path), inbox.credentials)
    assert await restarted.event(result.event.id) == result.event
    pending = await restarted.pending()
    assert len(pending) == 1
    assert pending[0].requested_generation == 1
    assert pending[0].completed_generation == 0
    assert pending[0].latest_event_id == result.event.id
    assert await rows(inbox, "payment_receipts") == 0


async def test_parallel_duplicates_keep_one_event_but_request_a_new_current_read(inbox):
    results = await asyncio.gather(*(receive(inbox) for _ in range(6)))
    assert sum(not result.duplicate for result in results) == 1
    assert all(result.event == results[0].event for result in results)
    pending = await inbox.pending()
    assert pending[0].requested_generation == 6
    assert await rows(inbox, "platega_callback_events") == 1
    assert await rows(inbox, "platega_reconciliation_signals") == 1


async def test_redelivery_after_dispute_reuses_history_and_still_requests_reconciliation(inbox):
    first = await receive(inbox)
    await complete(inbox, (await inbox.pending())[0])
    disputed = await receive(
        inbox, content=content(status="DISPUTED"), now=NOW + timedelta(minutes=1)
    )
    await complete(inbox, (await inbox.pending())[0])
    again = await receive(inbox, now=NOW + timedelta(minutes=2))
    assert again.duplicate is True
    assert again.event == first.event
    assert disputed.event.id != first.event.id
    pending = (await inbox.pending())[0]
    assert pending.requested_generation == 3
    assert pending.completed_generation == 2
    assert pending.latest_event_id == first.event.id
    assert pending.requested_at == NOW + timedelta(minutes=2)


async def test_completion_cannot_consume_a_new_signal_received_during_a_provider_read(inbox):
    await receive(inbox)
    selected = (await inbox.pending())[0]
    await receive(inbox, now=NOW + timedelta(seconds=1))
    await complete(inbox, selected)
    pending = (await inbox.pending())[0]
    assert pending.requested_generation == 2
    assert pending.completed_generation == 1
    await complete(inbox, pending)
    assert await inbox.pending() == ()
    # A slow completion cannot regress a newer completed generation.
    await complete(inbox, selected)
    assert await inbox.pending() == ()


async def test_separate_partial_refund_operations_are_not_deduplicated_by_status(inbox):
    one = content(
        status="PARTIALLY_REFUNDED", refundId="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeea", refundAmount=5
    )
    two = content(
        status="PARTIALLY_REFUNDED", refundId="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeeb", refundAmount=5
    )
    first, second = await receive(inbox, content=one), await receive(inbox, content=two)
    assert first.event.id != second.event.id
    assert await rows(inbox, "platega_callback_events") == 2
    assert (await inbox.pending())[0].requested_generation == 2


async def test_subscription_status_is_saved_but_not_queued_as_a_transaction(inbox):
    result = await receive(inbox, content=content(status="SUBSCRIPTION_ACTIVATED"))
    assert result.duplicate is False
    assert await inbox.event(result.event.id) == result.event
    assert await inbox.pending() == ()


async def test_two_authenticated_merchants_do_not_share_event_or_work_identity(inbox):
    # A distinct invented merchant can use the same provider UUID without crossing namespaces.
    another_merchant = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeec"
    credentials = inbox.credentials.model_copy(update={"merchant_id": UUID(another_merchant)})
    second = CallbackInbox(inbox.database, credentials)
    one = await receive(inbox)
    two = await receive(second, merchant=another_merchant)
    assert one.event.id != two.event.id
    assert await rows(inbox, "platega_reconciliation_signals") == 2
    assert len(await inbox.pending()) == 1
    assert len(await second.pending()) == 1
    with pytest.raises(CallbackConflict):
        await inbox.event(two.event.id)
    with pytest.raises(CallbackConflict):
        await second.event(one.event.id)


@pytest.mark.parametrize("failure", ["authorization", "payload"])
async def test_rejected_intake_does_not_create_event_or_signal(inbox, failure):
    data = b"not-json" if failure == "payload" else content()
    secret = "wrong" if failure == "authorization" else SECRET
    with pytest.raises(PlategaError):
        await receive(inbox, content=data, secret=secret)
    assert await rows(inbox, "platega_callback_events") == 0
    assert await rows(inbox, "platega_reconciliation_signals") == 0


@pytest.mark.parametrize("existing", [False, True])
async def test_signal_insert_failure_rolls_back_the_event_before_transport_acceptance(
    inbox, existing
):
    if existing:
        await receive(inbox)
    async with inbox.database.transaction() as connection:
        await connection.execute("""CREATE TRIGGER synthetic_signal_failure BEFORE INSERT ON
            platega_reconciliation_signals
            BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END""")
    with pytest.raises(aiosqlite.IntegrityError, match="synthetic interruption"):
        await receive(inbox)
    assert await rows(inbox, "platega_callback_events") == int(existing)
    if existing:
        assert (await inbox.pending())[0].requested_generation == 1
    async with inbox.database.transaction() as connection:
        await connection.execute("DROP TRIGGER synthetic_signal_failure")
    assert (await receive(inbox)).duplicate is existing


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE platega_callback_events SET kind='subscription'",
        "DELETE FROM platega_callback_events",
        "DELETE FROM platega_reconciliation_signals",
        "UPDATE platega_reconciliation_signals SET requested_generation=0",
    ],
)
async def test_native_guards_preserve_events_and_signal_history(inbox, mutation):
    await receive(inbox)
    async with inbox.database.transaction() as connection:
        with pytest.raises(aiosqlite.IntegrityError):
            await connection.execute(mutation)
    assert await rows(inbox, "platega_callback_events") == 1
    assert len(await inbox.pending()) == 1


@pytest.mark.parametrize("limit", [0, -1, True, 101])
async def test_pending_batch_is_strictly_bounded(inbox, limit):
    with pytest.raises(ValueError):
        await inbox.pending(limit=limit)


async def test_future_or_unknown_signal_completion_is_rejected(inbox):
    await receive(inbox)
    selected = (await inbox.pending())[0]
    future = replace(selected, requested_generation=selected.requested_generation + 1)
    with pytest.raises(CallbackConflict):
        await complete(inbox, future)
    assert len(await inbox.pending()) == 1


async def test_missing_event_lookup_does_not_disclose_another_record(inbox):
    with pytest.raises(CallbackConflict):
        await inbox.event(1)
