"""Real provider adapter plus native SQLite preserve the durable one-send boundary."""

import json

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.payments.issuance.models import CreationPhase, CreationUncertain
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.storage.database import Database
from tests.invoice_fixtures import CHECKOUT, count, get, issue
from tests.invoice_fixtures import issuance as issuance
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_platega_client import TRANSACTION
from tests.test_platega_client import settings as settings


@pytest.mark.parametrize("expiry", ["00:15:00", "00:14:59.125", "unavailable", None])
@pytest.mark.parametrize("status", [200, 201])
async def test_native_issue_records_the_http_result_and_restart_reuses_it(
    issuance, settings, expiry, status
):
    calls = []

    async def handle(request):
        calls.append(request)
        assert (await get(issuance)).phase == CreationPhase.REQUESTED
        assert request.method == "POST"
        assert request.content == issuance.prepared.content
        assert json.loads(request.content)["payload"] == "order:" + issuance.order.id
        async with issuance.orders.database.transaction() as connection:
            await connection.execute(
                "UPDATE customers SET first_name='Writer' WHERE telegram_id=100"
            )
        return httpx.Response(
            status,
            json={
                "transactionId": TRANSACTION,
                "url": CHECKOUT,
                "status": "PENDING",
                "expiresIn": expiry,
            },
        )

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        issuer = InvoiceIssuer(issuance.intents, client, clock=lambda: NOW)
        invoice = await issue(issuance, issuer)
        restarted = InvoiceIssuer(InvoiceIntents(Database(issuance.orders.database.path)), client)
        assert await issue(issuance, restarted) == invoice
    stored = await get(issuance)
    assert stored.invoice == invoice
    assert stored.phase == CreationPhase.ISSUED
    assert invoice.expires_in_seconds == {"00:15:00": 900, "00:14:59.125": 899}.get(expiry)
    assert await count(issuance, "payment_references") == 1
    assert await count(issuance, "payment_receipts") == 0
    assert await count(issuance, "commercial_order_holds") == 1
    assert len(calls) == 1


@pytest.mark.parametrize("outcome", ["timeout", "http_error", "invalid_json", "wrong_account"])
async def test_unknown_http_outcome_remains_non_sendable_after_restart(issuance, settings, outcome):
    calls = []

    def handle(request):
        calls.append(request)
        if outcome == "timeout":
            raise httpx.ReadTimeout("synthetic-private-diagnostic", request=request)
        if outcome == "http_error":
            return httpx.Response(500, content="synthetic-private-diagnostic")
        if outcome == "invalid_json":
            return httpx.Response(200, content="synthetic-private-diagnostic")
        return httpx.Response(
            200,
            json={
                "transactionId": TRANSACTION,
                "url": CHECKOUT,
                "status": "PENDING",
                "expiresIn": "00:15:00",
                "merchantId": TRANSACTION,
            },
        )

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        issuer = InvoiceIssuer(issuance.intents, client, clock=lambda: NOW)
        with pytest.raises(CreationUncertain):
            await issue(issuance, issuer)
        restarted = InvoiceIssuer(InvoiceIntents(Database(issuance.orders.database.path)), client)
        with pytest.raises(CreationUncertain):
            await issue(issuance, restarted)
    assert (await get(issuance)).phase == CreationPhase.UNKNOWN
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "commercial_order_holds") == 1
    assert len(calls) == 1
