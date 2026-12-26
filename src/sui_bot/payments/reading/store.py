"""Consistent read composition reuses the order, invoice, reference and receipt decoders."""

import aiosqlite

from sui_bot.integrations.platega.models import ExpectedPayment
from sui_bot.orders.application import store as applications
from sui_bot.orders.closure import store as closures
from sui_bot.orders.models import Order
from sui_bot.payments import refunds
from sui_bot.payments import store as payments
from sui_bot.payments.issuance import store as issuance
from sui_bot.payments.models import PaymentReference, matches_reference
from sui_bot.payments.obligations import store as obligations
from sui_bot.payments.problems import CONFLICT
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.payments.reconciliation import observations
from sui_bot.payments.reconciliation.models import ReadAttempt
from sui_bot.payments.recovery.models import RecoveryObservation
from sui_bot.payments.recovery.store import decode
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import from_timestamp


async def last_recovery(
    connection: aiosqlite.Connection, reference: PaymentReference
) -> RecoveryObservation | None:
    async with connection.execute(
        "SELECT * FROM recovery_history WHERE order_id=? "
        "ORDER BY observed_at DESC,recheck DESC,id DESC LIMIT 1",
        (reference.order_id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    result = decode(row)
    if not matches_reference(reference, result.evidence):
        raise RuntimeError("Stored recovery observation differs from its payment reference")
    return result


async def last_reconciliation(
    connection: aiosqlite.Connection, reference: PaymentReference
) -> ReadAttempt | None:
    value = await observations.latest(
        connection, reference.expected.merchant_id, reference.expected.transaction_id
    )
    if (
        value is not None
        and value.evidence is not None
        and (
            value.order_id != reference.order_id or not matches_reference(reference, value.evidence)
        )
    ):
        raise StoredDataError("Stored provider observation differs from its payment reference")
    return value


async def read(connection: aiosqlite.Connection, order: Order) -> FinancialOrder:
    creation = await issuance.load(connection, order.id, order.customer_ref)
    reference = await payments.reference(connection, order.id, order.customer_ref)
    latest, receipt, provider = None, None, None
    if reference is not None:
        if creation is not None:
            expected = ExpectedPayment(
                transaction_id=(
                    creation.invoice.transaction_id
                    if creation.invoice
                    else reference.expected.transaction_id
                ),
                merchant_id=creation.request.merchant_id,
                payload=creation.request.payload,
                amount_minor=creation.request.amount_minor,
            )
            if expected != reference.expected:
                raise RuntimeError("Stored invoice request differs from its payment reference")
        latest = await last_recovery(connection, reference)
        receipt = await payments.receipt(connection, reference)
        provider = await last_reconciliation(connection, reference)
    async with connection.execute(
        "SELECT 1 FROM commercial_order_holds WHERE customer_ref=? AND order_id=?",
        (order.customer_ref, order.id),
    ) as cursor:
        held = await cursor.fetchone() is not None
    closure = await closures.read(connection, order)
    obligation = await obligations.read(connection, order, receipt)
    async with connection.execute(
        "SELECT actor_id,authorized_at FROM manual_fulfillments WHERE order_id=?", (order.id,)
    ) as cursor:
        manual = await cursor.fetchone()
    application = await applications.read(connection, order.id)
    async with connection.execute(
        "SELECT EXISTS(SELECT 1 FROM access_decisions WHERE order_id=?),"
        "EXISTS(SELECT 1 FROM refunded_before_service WHERE order_id=?),"
        "EXISTS(SELECT 1 FROM expired_access_changes WHERE order_id=?),"
        "EXISTS(SELECT 1 FROM invoice_dismissals WHERE order_id=?),"
        f"{CONFLICT} FROM commercial_orders o WHERE o.id=?",
        (order.id,) * 5,
    ) as cursor:
        row = await cursor.fetchone()
        if row is None:
            raise StoredDataError("Missing order disposition")
        reviewed, refunded, expired, dismissed, conflict = map(bool, row)
    adjustment = await refunds.latest(connection, order.id)
    return FinancialOrder(
        order,
        creation,
        reference,
        latest,
        receipt,
        held,
        provider,
        closure,
        obligation,
        application,
        reviewed,
        from_timestamp(manual[1]) if manual else None,
        int(manual[0]) if manual else None,
        adjustment,
        refunded,
        expired,
        dismissed,
        await refunds.review_required(connection, order.id, adjustment),
        conflict,
    )
