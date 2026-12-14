"""Synthetic recovery actors and transactions share the real invoice/order setup."""

from decimal import Decimal

from sui_bot.integrations.platega.models import Transaction
from sui_bot.payments.issuance.models import Uncertainty
from sui_bot.payments.recovery.service import PaymentRecovery
from tests.test_catalog_drafts import NOW
from tests.test_payment_evidence import TRANSACTION, Reader

ACTOR = 300


def observation(issuance, **changes):
    request = issuance.prepared.request
    return Transaction(
        id=TRANSACTION,
        merchant_id=request.merchant_id,
        payload=request.payload,
        status="CONFIRMED",
        currency="RUB",
        amount=str(Decimal(request.amount_minor) / 100),
    ).model_copy(update=changes)


async def claim(issuance, *, unknown=False):
    await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    if unknown:
        await issuance.intents.unknown(
            issuance.order.id, issuance.orders.customer, Uncertainty.PROVIDER
        )


async def recover(issuance, *, reader=None, service=None, **changes):
    arguments = {
        "actor_id": ACTOR,
        "order_id": issuance.order.id,
        "customer_ref": issuance.orders.customer,
        "transaction_id": TRANSACTION,
        "reader": reader or Reader(observation(issuance)),
        "now": NOW,
    }
    arguments.update(changes)
    service = service or PaymentRecovery(issuance.orders.database, lambda actor: actor == ACTOR)
    return await service.recover(**arguments)


async def observations(issuance):
    async with (
        issuance.orders.database.connect() as connection,
        connection.execute("SELECT * FROM payment_recovery_observations ORDER BY id") as cursor,
    ):
        return [dict(row) for row in await cursor.fetchall()]
