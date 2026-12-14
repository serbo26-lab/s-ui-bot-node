"""Owner-bound frozen external attempts are shared by human and provider recovery."""

from uuid import UUID

import aiosqlite

from sui_bot.integrations.platega.models import ExpectedPayment
from sui_bot.payments import store as payments
from sui_bot.payments.issuance import store as issuance
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.payments.models import PaymentReferenceConflict


async def expected(
    connection: aiosqlite.Connection, order_id: str, customer_ref: str, transaction_id: UUID
) -> ExpectedPayment | None:
    intent = await issuance.load(connection, order_id, customer_ref)
    if intent is None or intent.phase == CreationPhase.PREPARED:
        return None
    if intent.invoice is not None and intent.invoice.transaction_id != transaction_id:
        raise PaymentReferenceConflict()
    value = ExpectedPayment(
        transaction_id=transaction_id,
        merchant_id=intent.request.merchant_id,
        payload=intent.request.payload,
        amount_minor=intent.request.amount_minor,
    )
    reference = await payments.reference(connection, order_id, customer_ref)
    if reference is not None and reference.expected != value:
        raise PaymentReferenceConflict()
    return value
