"""A matching card cannot prove that a rejected save changed the client."""

import asyncio

import aiosqlite
import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.reversal import Corrections
from sui_bot.orders.admission import require_clear
from sui_bot.orders.application.edits import Operation, Outcome, recorded
from sui_bot.orders.application.store import pending_for_actor
from sui_bot.payments.problems import statuses
from sui_bot.payments.reading.history import History, Mode
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.payments.reading.timeline import events
from sui_bot.storage.database import Database
from sui_bot.telegram.accounts.history import retryable
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_access_lifecycle import selection
from tests.test_native_paid_application import fund
from tests.test_service_corrections import refund, state
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def paid(issuance, kind):
    service, view, key, _ = await selection(
        issuance, kind, price=13000, group="Synthetic group", acknowledged=True
    )
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    return order


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_manual_match_during_conflict_never_grants_or_reverses(issuance, kind):
    db, panel = issuance.database, issuance.panel
    order = await paid(issuance, kind)
    manual, respond = asyncio.Event(), asyncio.Event()
    calls = []

    async def conflict(edit):
        calls.append(edit)
        current = panel.cards[0]
        current.update(edit.wire(EditableTrial.model_validate(current)))
        manual.set()
        await respond.wait()
        raise PanelError("client_identity_conflict", status=412)

    panel.edit_access = conflict
    worker = AccessWorker(db, panel, "primary", lambda: NOW)
    first = asyncio.create_task(worker.apply(order.id))
    try:
        await asyncio.wait_for(manual.wait(), timeout=10)
        before = panel.cards[0].copy()
        other = AccessWorker(Database(db.path), panel, "primary", lambda: NOW)
        observed = await other.apply(order.id)
        assert observed.phase == "claimed"
        assert not observed.can_readback
    finally:
        respond.set()
        denied = await first
    assert denied.phase == "needs_review"
    assert denied.edit_outcome == Outcome.REJECTED
    assert await other.apply(order.id) == denied
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.held
    assert saved.receipt
    assert not retryable(saved)
    await refund(db, order, NOW)
    await assert_settled(db, order)
    for _ in range(2):
        await Corrections(Database(db.path), panel, "primary").scan()
    assert panel.cards[0] == before
    assert len(calls) == 1
    assert not panel.writes
    async with db.transaction() as conn:
        for table in ("service_after", "service_corrections"):
            async with conn.execute(f"SELECT 1 FROM {table}") as cur:
                assert await cur.fetchone() is None
        with pytest.raises(aiosqlite.IntegrityError, match="Preserve"):
            await conn.execute("DELETE FROM native_edit_receipts")
        with pytest.raises(aiosqlite.IntegrityError, match="Missing native"):
            await conn.execute(
                "UPDATE commercial_access_applications SET phase='applied',"
                "native_client_id=10,observed_at=claimed_at"
            )


async def test_rejected_inverse_does_not_certify_an_operator_change(issuance):
    db, panel = issuance.database, issuance.panel
    order = await paid(issuance, "renew")
    await AccessWorker(db, panel, "primary", lambda: NOW).scan()
    await refund(db, order, NOW)

    async def conflict(edit):
        card = panel.cards[0]
        card.update(edit.wire(EditableTrial.model_validate(card)))
        raise PanelError("client_identity_conflict", status=412)

    panel.edit_access = conflict
    for _ in range(2):
        await Corrections(Database(db.path), panel, "primary").scan()
    assert await state(db, order) == "review"
    assert (await statuses(db, NOW))[order.id].reason == "correction"
    history = History(db, lambda actor: actor == 1)
    page = await history.page(1, staff=True, mode=Mode.PROBLEMS)
    assert [r.value.order.id for r in page.records] == [order.id]
    async with db.connect() as conn:
        assert await recorded(conn, Operation.APPLICATION, order.id) == Outcome.ACKNOWLEDGED
        assert await recorded(conn, Operation.CORRECTION, order.id) == Outcome.REJECTED
        timeline, _ = await events(conn, order.id, 0)
        assert {"native_acknowledged", "executed", "inverse_rejected"} <= {
            item.kind for item in timeline
        }
    assert len(panel.writes) == 1


async def assert_settled(db, order):
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    assert saved.receipt
    assert saved.refunded_before_service
    assert not saved.held
    assert saved.application.edit_outcome == Outcome.REJECTED
    async with db.connect() as conn:
        await require_clear(conn, order.customer_ref)
        assert not await pending_for_actor(conn, 100, "primary")


@pytest.mark.parametrize("fault", ["connect", "connect_timeout", "pool", "preflight", "rejected"])
async def test_full_refund_while_command_fails_before_service(issuance, native_settings, fault):
    db, panel = issuance.database, issuance.panel
    order = await paid(issuance, "renew")

    async def transport(request):
        if request.method == "GET":
            if fault == "preflight":
                raise httpx.ReadTimeout("Preflight failed")
            return httpx.Response(
                200, json=envelope({"client": panel.cards[0], "revision": "f" * 64})
            )
        if fault == "rejected":
            return httpx.Response(200, json=envelope(None, success=False))
        raise {
            "connect": httpx.ConnectError,
            "connect_timeout": httpx.ConnectTimeout,
            "pool": httpx.PoolTimeout,
        }[fault]("Request never sent")

    settings = native_settings.model_copy(update={"conditional_client_writes": True})
    async with NativePanelClient(settings, transport=httpx.MockTransport(transport)) as native:

        async def submit(edit):
            await refund(db, order, NOW)
            try:
                await native.edit_access(edit)
            finally:
                card = panel.cards[0]
                card.update(edit.wire(EditableTrial.model_validate(card)))

        panel.edit_access = submit
        await AccessWorker(db, panel, "primary", lambda: NOW).scan()
    await assert_settled(Database(db.path), order)
    snapshot = panel.cards[0].copy()
    await Corrections(Database(db.path), panel, "primary").scan()
    assert panel.cards[0] == snapshot
    assert not panel.writes


async def test_transient_preflight_recovers_before_single_conditional_post(
    issuance, native_settings
):
    panel = issuance.panel
    order = await paid(issuance, "renew")
    methods = []

    async def transport(request):
        methods.append(request.method)
        if len(methods) == 1:
            return httpx.Response(503)
        if request.method == "GET":
            return httpx.Response(
                200,
                json=envelope(
                    {"client": panel.cards[0], "revision": "a" * 64, "pauseVersion": "0"}
                ),
            )
        panel.cards[0].update(panel.writes[0].wire(EditableTrial.model_validate(panel.cards[0])))
        return httpx.Response(200, json=envelope(True))

    settings = native_settings.model_copy(update={"conditional_client_writes": True})
    async with NativePanelClient(settings, transport=httpx.MockTransport(transport)) as native:

        async def submit(edit):
            panel.writes.append(edit)
            await native.edit_access(edit)

        panel.edit_access = submit
        worker = AccessWorker(issuance.database, panel, "primary", lambda: NOW)
        await worker.scan()
        await worker.scan()
    assert methods == ["GET", "GET", "POST"]
    saved = await FinancialOrders(issuance.database).get(order.id, order.customer_ref)
    assert saved.application.phase == "applied"
