"""An admin can restrict the customer while a confirmation is reading the panel."""

from unittest.mock import AsyncMock
from uuid import uuid4

import aiosqlite
import pytest
from aiogram.types import CallbackQuery, Chat, Message, User

from sui_bot.content.models import RichText
from sui_bot.orders.models import OrderKind
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.restrictions.admission import CustomerBlocked, incoming
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.restrictions.guard import RestrictionGuard
from sui_bot.trials.models import Phase
from tests import invoice_fixtures, trial_fixtures
from tests.invoice_fixtures import get, issue
from tests.test_orders import NOW, count, reserve
from tests.test_orders import orders as orders

invoice = invoice_fixtures.issuance
trial = trial_fixtures.issuance


async def restrict(database, blocked=True):
    store = Restrictions(database, lambda actor: actor == 300)
    await store.change(
        300,
        100,
        blocked,
        "Example",
        expected_revision=(await store.read(100)).revision,
        command_id=uuid4().hex,
        now=NOW,
    )


def guard(database, *, promoted=False):
    restrictions = Restrictions(database, lambda actor: promoted and actor == 100)
    content = AsyncMock()
    content.get.return_value = RichText("Restricted")
    return RestrictionGuard(restrictions, content, AsyncMock())


def callback():
    user = User(id=100, is_bot=False, first_name="Example")
    message = Message(message_id=7, date=NOW, chat=Chat(id=100, type="private"), from_user=user)
    return CallbackQuery(
        id="confirm", from_user=user, message=message, data="example", chat_instance="example"
    )


@pytest.mark.parametrize("kind", list(OrderKind))
async def test_block_commits_between_intake_and_order_reservation(orders, kind):
    intake = guard(orders.database)

    async def confirm(event, data):
        await restrict(orders.database)
        await reserve(orders, kind=kind)

    await intake(confirm, callback(), {})
    intake.bot.answer_callback_query.assert_awaited_once_with(
        "confirm", "Restricted", show_alert=True
    )
    assert await count(orders) == 0
    assert await orders.ledger.active(orders.customer) is None
    assert incoming.get() is None
    await restrict(orders.database, False)
    assert (await reserve(orders, kind=kind)).snapshot.kind == kind


async def test_promoted_customer_is_protected_only_inside_their_own_update(orders):
    await restrict(orders.database)

    async def confirm(event, data):
        return await reserve(orders)

    saved = await guard(orders.database, promoted=True)(confirm, callback(), {})
    assert saved == await reserve(orders)
    assert incoming.get() is None
    with pytest.raises(CustomerBlocked):
        await reserve(orders, request="c" * 32)


async def test_unissued_invoice_never_reaches_provider_but_issued_one_replays(invoice):
    await restrict(invoice.orders.database)
    with pytest.raises(CustomerBlocked):
        await issue(invoice)
    assert invoice.creator.calls == []
    assert (await get(invoice)).phase == CreationPhase.PREPARED
    await restrict(invoice.orders.database, False)
    receipt = await issue(invoice)
    await restrict(invoice.orders.database)
    assert await issue(invoice) == receipt
    assert len(invoice.creator.calls) == 1


@pytest.mark.parametrize("reserved", [False, True])
async def test_block_prevents_new_trial_and_first_native_claim(trial, reserved):
    if reserved:
        await trial.service.prepare(100)
    await restrict(trial.database)
    with pytest.raises(CustomerBlocked):
        await trial.service.issue(100)
    assert not trial.panel.writes
    pending = await trial.service.existing(100)
    if reserved:
        assert pending.phase == Phase.RESERVED
    else:
        assert pending is None
    await restrict(trial.database, False)
    assert (await trial.service.issue(100)).phase == Phase.ISSUED
    assert len(trial.panel.writes) == 1


async def test_missing_current_restriction_table_stops_first_reservation(orders):
    async with orders.database.transaction() as con:
        await con.execute("DROP TABLE customer_restrictions")
    with pytest.raises(aiosqlite.OperationalError):
        await reserve(orders)
    assert await count(orders) == 0
