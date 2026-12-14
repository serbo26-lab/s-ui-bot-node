"""Actual GET transport composes with the durable recovery ledger without a SQL writer."""

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.integrations.platega.errors import PlategaError
from tests.invoice_fixtures import count
from tests.invoice_fixtures import issuance as issuance
from tests.recovery_fixtures import claim, observations, recover
from tests.test_orders import orders as orders
from tests.test_platega_client import API, MERCHANT, SECRET, TRANSACTION
from tests.test_platega_client import settings as settings


@pytest.mark.parametrize("status", ["PENDING", "CONFIRMED", "CANCELED", "DISPUTED"])
async def test_real_get_is_authenticated_unlocked_and_does_not_repeat_post(
    issuance, settings, status
):
    await claim(issuance, unknown=True)
    calls = []

    async def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url == API + "transaction/" + TRANSACTION
        assert request.headers["X-MerchantId"] == MERCHANT
        assert request.headers["X-Secret"] == SECRET
        assert not request.content
        async with issuance.orders.database.transaction() as connection:
            await connection.execute(
                "UPDATE customers SET first_name='Writer' WHERE telegram_id=100"
            )
        return httpx.Response(
            200,
            json={
                "id": TRANSACTION,
                "mechantId": MERCHANT,
                "payload": issuance.prepared.request.payload,
                "status": status,
                "paymentDetails": {"amount": 90, "currency": "RUB"},
            },
        )

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        result = await recover(issuance, reader=client)
    assert (result.receipt is not None) == (status == "CONFIRMED")
    assert result.observation.evidence.provider_status == status
    assert len(calls) == 1
    assert issuance.creator.calls == []
    assert await count(issuance, "commercial_order_holds") == 1


@pytest.mark.parametrize("failure", ["timeout", "redirect", "not_found", "malformed"])
async def test_http_uncertainty_never_becomes_a_terminal_or_paid_fact(issuance, settings, failure):
    await claim(issuance)
    calls = []

    def handle(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("synthetic-private-diagnostic", request=request)
        code = {"redirect": 302, "not_found": 404, "malformed": 200}[failure]
        return httpx.Response(code, content="synthetic-private-diagnostic")

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError):
            await recover(issuance, reader=client)
    assert len(calls) == 1
    assert await observations(issuance) == []
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "payment_receipts") == 0
