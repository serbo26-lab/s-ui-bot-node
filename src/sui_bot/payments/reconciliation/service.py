"""One independent GET mechanism handles scheduled and callback-requested reconciliation."""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from pydantic import ValidationError

from sui_bot.integrations.platega.errors import PaymentConflict, PlategaError
from sui_bot.integrations.platega.models import Transaction
from sui_bot.integrations.platega.verification import correlate_transaction, verify_payment
from sui_bot.payments.models import PaymentReader, PaymentReferenceConflict, PaymentUnavailable
from sui_bot.payments.reconciliation import processing, resolution
from sui_bot.payments.reconciliation.models import Code, ReconciliationResult
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.storage.errors import StoredDataError


def utc_now() -> datetime:
    return datetime.now(UTC)


PROVIDER_CODES = {
    "transport_error": Code.PROVIDER_TRANSPORT,
    "unexpected_response": Code.PROVIDER_RESPONSE,
    "protocol_error": Code.PROVIDER_PROTOCOL,
    "response_too_large": Code.PROVIDER_SIZE,
}
CONFLICT_CODES = {
    name: Code("verification_" + name)
    for name in ("transaction", "merchant", "payload", "currency", "amount")
}


class ProviderReconciler:
    def __init__(
        self,
        work: ReconciliationWork,
        reader: PaymentReader,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.work, self.reader, self.clock = work, reader, clock

    async def run(self, transaction_id: UUID | str | None = None) -> ReconciliationResult | None:
        selected = await self.work.claim(now=self.clock(), transaction_id=transaction_id)
        if selected is None:
            return None
        try:
            raw = await self.reader.transaction(selected.transaction_id)
            observed = Transaction.model_validate(raw)
            async with self.work.database.connect() as connection:
                await connection.execute("BEGIN")
                target = await resolution.resolve(connection, selected, observed)
            evidence = correlate_transaction(target.expected, observed)
            money = (
                verify_payment(target.expected, observed)
                if observed.status == "CONFIRMED"
                else None
            )
            return await processing.matched(
                self.work.database, selected, target, observed, evidence, money, self.clock()
            )
        except PlategaError as error:
            code = PROVIDER_CODES.get(error.code, Code.PROVIDER_ERROR)
        except PaymentConflict as error:
            code = CONFLICT_CODES.get(error.reason, Code.REFERENCE_CONFLICT)
        except PaymentReferenceConflict, PaymentUnavailable:
            code = Code.REFERENCE_CONFLICT
        except resolution.Unmatched:
            code = Code.UNMATCHED
        except StoredDataError:
            code = Code.LOCAL_INTEGRITY
        except ValidationError:
            code = Code.DATA_INVALID
        return await processing.failed(self.work.database, selected, code, self.clock())
