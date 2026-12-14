"""A durable claim precedes the only provider call; uncertainty never resends it."""

from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.integrations.platega.creation import CreatedInvoice
from sui_bot.payments.issuance.models import CreationUncertain, InvoiceCreator, Uncertainty
from sui_bot.payments.issuance.repository import InvoiceIntents


def utc_now() -> datetime:
    return datetime.now(UTC)


class InvoiceIssuer:
    def __init__(
        self,
        intents: InvoiceIntents,
        creator: InvoiceCreator,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.intents, self.creator, self.clock = intents, creator, clock

    async def issue(self, order_id: str, customer_ref: str) -> CreatedInvoice:
        claim = await self.intents.claim(order_id, customer_ref, now=self.clock())
        if not claim.send:
            if claim.intent.invoice is not None:
                return claim.intent.invoice
            raise CreationUncertain()
        try:
            invoice = CreatedInvoice.model_validate(
                await self.creator.create(claim.intent.request, content=claim.intent.content)
            )
        except Exception:
            await self._unknown(order_id, customer_ref, Uncertainty.PROVIDER)
            raise CreationUncertain() from None
        try:
            saved = await self.intents.complete(order_id, customer_ref, invoice, now=self.clock())
        except Exception:
            await self._unknown(order_id, customer_ref, Uncertainty.LOCAL_COMMIT)
            raise CreationUncertain() from None
        if saved.invoice is None:
            raise RuntimeError("A committed invoice has no recorded result")
        return saved.invoice

    async def _unknown(self, order_id: str, customer_ref: str, reason: Uncertainty) -> None:
        try:
            await self.intents.unknown(order_id, customer_ref, reason)
        except Exception:
            # The committed requested phase already forbids a second send, even if the
            # optional diagnostic marker cannot be written (for example, on a full disk).
            return
