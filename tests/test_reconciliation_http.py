"""The real provider GET adapter composes with the queue without a SQL writer."""

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.payments.reconciliation.models import Code
from tests.invoice_fixtures import count, issue
from tests.invoice_fixtures import issuance as issuance
from tests.reconciliation_fixtures import system
from tests.test_orders import orders as orders
from tests.test_platega_client import API, MERCHANT, SECRET, TRANSACTION
from tests.test_platega_client import settings as settings


@pytest.mark.parametrize("status", ["PENDING", "CONFIRMED"])
async def test_get_observes_committed_claim_and_allows_an_independent_writer(
    issuance, settings, status
):
    await issue(issuance)
    calls = []
    context = system(issuance)

    async def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url == API + "transaction/" + TRANSACTION
        assert request.headers["X-MerchantId"] == MERCHANT
        assert request.headers["X-Secret"] == SECRET
        assert not request.content
        assert (await context.work.get(TRANSACTION)).lease_token is not None
        async with context.work.database.transaction() as connection:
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
        context.service.reader = client
        result = await context.service.run()
    assert result.attempt.code == Code.MATCHED
    assert (result.receipt is not None) == (status == "CONFIRMED")
    assert len(calls) == 1
    assert await count(issuance, "commercial_order_holds") == 1
