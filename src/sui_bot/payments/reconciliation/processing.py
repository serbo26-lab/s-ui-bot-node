"""A fenced commit records money, provenance and work progress atomically."""

from datetime import datetime, timedelta

from pydantic import ValidationError

from sui_bot.integrations.platega.models import CorrelatedTransaction, Transaction, VerifiedPayment
from sui_bot.orders.closure.provider import close_canceled
from sui_bot.payments import refunds
from sui_bot.payments import store as payments
from sui_bot.payments.models import PaymentReferenceConflict
from sui_bot.payments.reconciliation import observations, queue, resolution
from sui_bot.payments.reconciliation.models import Claim, Code, ReconciliationResult
from sui_bot.storage.database import Database
from sui_bot.storage.errors import StoredDataError


def interval(status: str) -> timedelta:
    if status == "CONFIRMED":
        return timedelta(hours=6)
    if status in {
        "FAILED",
        "CANCELED",
        "EXPIRED",
        "DISPUTED",
        "CHARGEBACKED",
        "PARTIALLY_REFUNDED",
    }:
        return timedelta(hours=1)
    return timedelta(minutes=1)


async def matched(
    database: Database,
    selected: Claim,
    target: resolution.Target,
    observed: Transaction,
    evidence: CorrelatedTransaction,
    money: VerifiedPayment | None,
    now: datetime,
) -> ReconciliationResult:
    async with database.transaction() as connection:
        await queue.require(connection, selected)
        current = await resolution.resolve(connection, selected, observed)
        if current != target:
            raise PaymentReferenceConflict()
        reference = await payments.register(
            connection,
            target.order_id,
            target.customer_ref,
            selected.transaction_id,
            selected.merchant_id,
            now,
        )
        receipt = (
            await payments.record(connection, reference, money, now)
            if money is not None
            else await payments.receipt(connection, reference)
        )
        attempt = await observations.record(
            connection, selected, Code.MATCHED, now, order_id=target.order_id, evidence=evidence
        )
        await refunds.record(connection, attempt, observed, receipt)
        await close_canceled(connection, selected, reference, attempt, now)
        await queue.finish(
            connection, selected, Code.MATCHED, now, delay=interval(evidence.provider_status)
        )
        return ReconciliationResult(attempt, receipt)


async def failed(
    database: Database, selected: Claim, code: Code, now: datetime
) -> ReconciliationResult:
    async with database.transaction() as connection:
        current = await queue.require(connection, selected)
        receipt = None
        try:
            reference = await payments.by_transaction(
                connection, selected.merchant_id, selected.transaction_id
            )
            if reference is not None:
                receipt = await payments.receipt(connection, reference)
        except StoredDataError:
            code = Code.LOCAL_INTEGRITY
        except ValidationError:
            code = Code.DATA_INVALID
        attempt = await observations.record(connection, selected, code, now)
        delay = timedelta(seconds=min(3600, 10 * 2 ** min(current.failure_streak, 9)))
        await queue.finish(connection, selected, code, now, delay=delay)
        return ReconciliationResult(attempt, receipt)
