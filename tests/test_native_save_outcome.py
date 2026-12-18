"""Old panels can fail to reload partial data after a committed ordinary save."""

import json
from urllib.parse import parse_qs

import httpx
import pytest

from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.orders.application.edits import Outcome
from sui_bot.orders.application.models import ApplicationPhase
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.payments.reading.repository import FinancialOrders
from sui_bot.storage.database import Database
from tests.native_panel_fixtures import detail, envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_catalog_publication import catalog as catalog
from tests.test_native_paid_application import fund, order_for, service_for
from tests.test_purchase_checkout import checkout as checkout


@pytest.mark.parametrize("conditional", [False, True])
@pytest.mark.parametrize("committed", [False, True])
@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        (envelope(None, success=False, msg="clients: synthetic failure"), Outcome.UNKNOWN),
        ({"success": False}, Outcome.UNKNOWN),
        (envelope(None), Outcome.UNKNOWN),
        (envelope({"reloadRequired": True}, msg="saved_refresh_required"), Outcome.ACKNOWLEDGED),
    ],
)
async def test_new_client_needs_exact_readback_even_after_refresh_failure(
    checkout, native_settings, conditional, committed, reply, outcome
):
    order = await order_for(checkout)
    await fund(checkout, order)
    panel, application = service_for(checkout)
    calls = []

    async def transport(request):
        calls.append(request.method)
        assert request.url.path.endswith("/save")
        form = parse_qs(request.content.decode(), strict_parsing=True)
        assert form["object"] == ["clients"]
        assert form["action"] == ["new"]
        if committed:
            panel.cards.append(detail(id=20, **json.loads(form["data"][0])))
        return httpx.Response(200, json=reply)

    settings = native_settings.model_copy(update={"conditional_client_writes": conditional})
    async with NativePanelClient(settings, transport=httpx.MockTransport(transport)) as native:
        panel.create_client = native.create_client
        result = await application.run(order.id, order.customer_ref)
        db = Database(checkout.database.path)
        restarted = PaidPurchase(db, panel, "panel-one")
        assert await restarted.run(order.id, order.customer_ref) == result
    assert calls == ["POST"]
    assert result.edit_outcome == outcome
    saved = await FinancialOrders(db).get(order.id, order.customer_ref)
    if committed:
        assert result.phase == ApplicationPhase.APPLIED
        assert result.client_id == 20
        assert not saved.held
    else:
        assert result.phase == ApplicationPhase.NEEDS_REVIEW
        assert saved.held


@pytest.mark.parametrize(
    "reply",
    [{"success": False}, envelope(None, success=False, msg=3), envelope(True, success=False)],
)
async def test_malformed_conditional_rejection_is_uncertain(native_settings, reply):
    card = detail(remark="", inbounds=[], links=[])

    async def transport(request):
        if request.method == "GET":
            return httpx.Response(200, json=envelope({"client": card, "revision": "b" * 64}))
        assert request.url.path.endswith("/saveClientIfCurrent")
        return httpx.Response(200, json=reply)

    settings = native_settings.model_copy(update={"conditional_client_writes": True})
    async with NativePanelClient(settings, transport=httpx.MockTransport(transport)) as panel:
        current = await panel.client_for_save(card["id"])
        with pytest.raises(PanelCommandOutcomeUnknown):
            await panel.save_current(current, "links", [])
