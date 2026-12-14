"""Authorized provider reads recover existing attempts without holding a SQL writer."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from sui_bot.identifiers import positive
from sui_bot.integrations.platega.models import identifier
from sui_bot.integrations.platega.verification import correlate_transaction, verify_payment
from sui_bot.payments import attempts
from sui_bot.payments import store as payments
from sui_bot.payments.models import PaymentReader, PaymentReferenceConflict
from sui_bot.payments.recovery import store
from sui_bot.payments.recovery.models import RecoveryResult, RecoveryUnavailable
from sui_bot.storage.database import Database


class PaymentRecovery:
    def __init__(self, database: Database, administrator: Callable[[int], bool]) -> None:
        self.database, self.administrator = database, administrator

    def require(self, actor_id: int) -> None:
        positive(actor_id)
        if not self.administrator(actor_id):
            raise RecoveryUnavailable()

    async def recover(
        self,
        actor_id: int,
        order_id: str,
        customer_ref: str,
        transaction_id: UUID | str,
        reader: PaymentReader,
        *,
        now: datetime,
    ) -> RecoveryResult:
        self.require(actor_id)
        transaction = identifier(transaction_id)
        async with self.database.connect() as connection:
            selected = await attempts.expected(connection, order_id, customer_ref, transaction)
        if selected is None:
            raise RecoveryUnavailable()
        observed = await reader.transaction(transaction)
        match = correlate_transaction(selected, observed)
        money = verify_payment(selected, observed) if match.provider_status == "CONFIRMED" else None
        async with self.database.transaction() as connection:
            self.require(actor_id)
            current = await attempts.expected(connection, order_id, customer_ref, transaction)
            if current is None:
                raise RecoveryUnavailable()
            if current != selected:
                raise PaymentReferenceConflict()
            reference = await payments.register(
                connection, order_id, customer_ref, transaction, current.merchant_id, now
            )
            observation = await store.append(connection, order_id, match, actor_id, now)
            receipt = (
                await payments.record(connection, reference, money, now)
                if money is not None
                else await payments.receipt(connection, reference)
            )
            return RecoveryResult(reference, observation, receipt)
