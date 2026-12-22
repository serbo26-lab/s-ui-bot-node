"""Exercise the real payment adapter without a provider account or network."""

import json

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.orders.checkout.payment import PurchasePayments
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.payments.reconciliation.models import Code
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.payments.reconciliation.service import ProviderReconciler
from sui_bot.storage.database import Database
from tests.test_catalog_publication import catalog as catalog
from tests.test_native_paid_application import order_for, service_for
from tests.test_platega_client import API, MERCHANT, TRANSACTION
from tests.test_platega_client import settings as settings
from tests.test_purchase_checkout import checkout as checkout


@pytest.mark.parametrize("fee", [0, 3.75])
async def test_checkout_survives_timeout_and_duplicate_confirmation(checkout, settings, fee):
    order = await order_for(checkout)
    panel, service = service_for(checkout)
    issued = {}
    statuses = iter(["PENDING", "timeout", "CONFIRMED", "CONFIRMED"])

    def clock():
        return checkout.clock.now

    def handle(request):
        if request.method == "POST":
            assert request.url == API + "v2/transaction/process"
            assert not issued
            issued.update(json.loads(request.content))
            assert issued["paymentDetails"] == {"amount": 90, "currency": "RUB"}
            return httpx.Response(
                200,
                json={
                    "transactionId": TRANSACTION,
                    "url": API + "checkout",
                    "status": "PENDING",
                    "expiresIn": "00:30:00",
                },
            )
        assert request.method == "GET"
        assert request.url == API + "transaction/" + TRANSACTION
        status = next(statuses)
        if status == "timeout":
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        body = {
            "id": TRANSACTION,
            "merchantId": MERCHANT,
            "payload": issued["payload"],
            "status": status,
            "paymentDetails": issued["paymentDetails"],
        }
        if status == "CONFIRMED":
            body.update(
                paymentDetails={"amount": 90 + fee, "currency": "RUB"},
                paidAmount=90 + fee,
                pendingAmount=0,
                refundedAmount=0,
                comission=fee,
                comissionType=0,
            )
        return httpx.Response(200, json=body)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        db = checkout.database
        payments = PurchasePayments(
            db,
            InvoiceIssuer(InvoiceIntents(db), client, clock=clock),
            client.merchant_id,
            API + "return",
            lambda _: None,
            clock=clock,
        )
        invoice = await payments.issue(100, order.id, "Synthetic")
        transaction = invoice.reference.expected.transaction_id
        for index, code in enumerate(
            [Code.MATCHED, Code.PROVIDER_TRANSPORT, Code.MATCHED, Code.MATCHED]
        ):
            work = ReconciliationWork(Database(db.path), client.merchant_id)
            previous = await work.get(transaction)
            checkout.clock.now = max(clock(), previous.next_attempt_at)
            result = await ProviderReconciler(work, client, clock=clock).run(transaction)
            assert result.attempt.code == code
            await PaidPurchaseWorker(service).apply_pending()
            assert len(panel.writes) == int(index >= 2)
            if index >= 2:
                evidence = result.receipt.evidence
                assert evidence.order_amount_minor == 9000
                assert evidence.customer_fee_minor == int(fee * 100)
                assert evidence.received_amount_minor == 9000 + int(fee * 100)
