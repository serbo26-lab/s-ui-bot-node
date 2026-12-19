"""Credit one reviewed subscription without overriding later administrative decisions."""

import pytest

from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.trial_conversion import EditableTrial
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.access.terms import destination
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage.database import Database
from tests.test_access_lifecycle import STAMP, frame, selection
from tests.test_native_paid_application import fund
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_retained_usage_cannot_consume_the_whole_new_quota(issuance, kind):
    service, view, key, plan = await selection(issuance, kind, price=13000)
    original = issuance.panel.cards[0]
    edit = destination(await issuance.panel.client(10), plan.snapshot, now=STAMP, full=plan.full)
    for used in (1000, 1001):
        original.update(up=used - 10, down=10)
        with pytest.raises(ApplicationUnavailable):
            await service.prepare(view, plan.choice, NOW)
        with pytest.raises(ApplicationUnavailable):
            await service.confirm(view, key, NOW)
        card = EditableTrial.model_validate(original)
        with pytest.raises(PanelError):
            edit.wire(card)
    original.update(up=989)
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    original.update(up=990)
    worker = AccessWorker(issuance.database, issuance.panel, "primary", lambda: NOW)
    with pytest.raises(ApplicationUnavailable):
        await worker.apply(order.id)
    value = await FinancialOrders(issuance.database).get(order.id, order.customer_ref)
    assert value.receipt
    assert value.held
    assert not value.application
    assert not issuance.panel.writes


async def test_technical_group_edit_omits_status(issuance):
    await selection(issuance, "renew")
    for enabled in (False, True):
        issuance.panel.cards[0].update(enable=enabled)
        client = EditableTrial.model_validate(issuance.panel.cards[0])
        payload = preserve(client, "Different").wire(client)
        assert "enable" not in payload
        assert payload["group"] == "Different"


@pytest.mark.parametrize("kind", ["renew", "change"])
async def test_admin_disable_after_execution_survives_duplicate_receipt_and_restart(issuance, kind):
    service, view, key, _ = await selection(issuance, kind, price=13000)
    order = await service.confirm(view, key, NOW)
    await fund(issuance, order)
    worker = AccessWorker(issuance.database, issuance.panel, "primary", lambda: NOW)
    assert (await worker.apply(order.id)).phase == "applied"
    assert issuance.panel.cards[0]["enable"]
    issuance.panel.cards[0].update(enable=False)
    before = issuance.panel.cards[0].copy()
    await fund(issuance, order)
    restarted = AccessWorker(
        Database(issuance.database.path), issuance.panel, "primary", lambda: NOW
    )
    assert (await restarted.apply(order.id)).phase == "applied"
    await restarted.scan()
    assert issuance.panel.cards[0] == before
    assert len(issuance.panel.writes) == 1


async def test_disable_between_confirmation_and_claim_holds_money(issuance):
    service, _, _, plan = await selection(issuance, "renew")
    issuance.panel.cards[0].update(enable=True)
    view = await frame(issuance.database, NOW)
    request, _ = await service.prepare(view, plan.choice, NOW)
    order = await service.confirm(await frame(issuance.database, NOW, view.token), request, NOW)
    await fund(issuance, order)
    issuance.panel.cards[0].update(enable=False)
    await AccessWorker(issuance.database, issuance.panel, "primary", lambda: NOW).scan()
    value = await FinancialOrders(issuance.database).get(order.id, order.customer_ref)
    assert value.receipt
    assert value.held
    assert not value.application
    assert not issuance.panel.writes
