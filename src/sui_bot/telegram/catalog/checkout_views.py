"""Present reviewed terms and the current state of one owner-scoped order."""

from datetime import datetime

from pydantic import JsonValue

from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.orders.application.models import ApplicationPhase
from sui_bot.orders.checkout.models import PurchaseProposal
from sui_bot.orders.checkout.payment import can_request
from sui_bot.orders.models import RequestKey
from sui_bot.payments.reading.models import FinancialOrder, PaymentKnowledge
from sui_bot.quantities import decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.subscriptions.labels import subscription_label

REVIEW = "customer.checkout.review"
PAYMENT = "customer.checkout.order"


class ReviewParams(Params):
    request_key: RequestKey


class PaymentParams(Params):
    order_id: RequestKey


def payment_url(value: FinancialOrder, now: datetime) -> str | None:
    intent = value.creation
    if (
        value.adjustment is not None
        or value.settlement_review
        or value.verification_conflict
        or value.dismissed
        or value.manual_at is not None
        or value.closure is not None
        or value.receipt is not None
        or intent is None
    ):
        return None
    invoice = intent.invoice
    if invoice is None or invoice.status != "PENDING" or intent.started_at is None:
        return None
    last_read = value.last_reconciliation
    if last_read is not None and (
        last_read.evidence is None or last_read.evidence.provider_status != "PENDING"
    ):
        return None
    if invoice.expires_in_seconds is not None:
        elapsed = (now - intent.started_at).total_seconds()
        if elapsed >= invoice.expires_in_seconds:
            return None
    return invoice.checkout_url.get_secret_value()


def applied_copy_key(kind: str) -> str:
    return {
        "renew": "checkout.status.renewed",
        "change": "checkout.status.changed",
        "purchase": "checkout.status.applied",
    }[kind]


def status_copy_key(value: FinancialOrder, url: str | None) -> str:
    status = status_key(value, url)
    if status == "applied":
        return applied_copy_key(value.order.snapshot.kind)
    return "checkout.status." + status


def status_key(value: FinancialOrder, url: str | None) -> str:
    if value.refunded_before_service:
        return "refunded_before_service"
    if value.adjustment and value.adjustment.state == "full":
        return "refunded"
    if value.expired_change:
        return "change_expired" if value.order.snapshot.charge.amount_minor else "free_expired"
    if value.application is not None:
        if value.application.phase == ApplicationPhase.APPLIED and (
            value.settlement_review or value.verification_conflict
        ):
            return "applied_review"
        phase = {ApplicationPhase.APPLIED: "applied", ApplicationPhase.NEEDS_REVIEW: "review"}.get(
            value.application.phase
        )
        if phase is not None:
            return phase
    if value.settlement_review or value.verification_conflict:
        return "review"
    return payment_status(value, url)


def payment_status(value: FinancialOrder, url: str | None) -> str:
    if value.knowledge == PaymentKnowledge.NO_CHARGE:
        return "free"
    if value.manual_at is not None and value.receipt is None:
        return "manual"
    if value.receipt is not None:
        return "paid"
    if value.closure is not None:
        return "closed"
    if value.dismissed:
        return "dismissed"
    if value.knowledge == PaymentKnowledge.TRANSACTION_KNOWN:
        return "payable" if url is not None else "unavailable"
    if value.knowledge == PaymentKnowledge.OUTCOME_UNKNOWN:
        return "uncertain"
    return "waiting"


class CheckoutViews:
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def review(self, proposal: PurchaseProposal) -> Screen:
        terms = await period_fields(self.copy, PeriodValues.from_period(proposal.selection.period))
        charge = proposal.charge
        limit = proposal.group.ip_limit.limit
        access = (
            await self.copy.fill(
                "checkout.convert_trial", name=subscription_label(proposal.trial.client_name)
            )
            if proposal.trial is not None
            else await self.copy.content.get("checkout.new_access")
        )
        rows: list[tuple[ScreenButton, ...]] = [
            (ScreenButton(await self.copy.text("checkout.confirm"), "confirm", style="primary"),)
        ]
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            RichText(proposal.selection.offer.metadata.title),
            await self.copy.fill(
                "checkout.review",
                days=terms["days"],
                quota=terms["quota"],
                reset=terms["reset"],
                price=terms["price"],
                discount=decimal_ratio(charge.discount_minor, 100, 2),
                charge=decimal_ratio(charge.amount_minor, 100, 2),
                locations=str(proposal.group.locations_count),
                ip_limit=str(limit)
                if limit is not None
                else await self.copy.text("access.ip.unlimited"),
                access=access,
            ),
            ViewState(
                route=REVIEW,
                params=ReviewParams(request_key=proposal.request_key).model_dump(),
                actions={"confirm": {}},
            ),
            tuple(rows),
        )

    async def payment(self, value: FinancialOrder, *, now: datetime, back: bool) -> Screen:
        url = payment_url(value, now)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if url is not None:
            rows.append((await controls.payment_link(self.copy, url),))
        if can_request(value):
            actions["issue"] = {}
            actions["abandon"] = {}
            rows.append((await controls.button(self.copy, "checkout.abandon", "abandon"),))
            rows.append((await controls.button(self.copy, "checkout.issue", "issue"),))
        rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        snapshot = value.order.snapshot
        return Screen(
            await self.copy.content.get("checkout.order"),
            await self.copy.fill(
                "checkout.payment",
                order=value.order.id,
                kind=await self.copy.text("history." + snapshot.kind),
                title=snapshot.metadata.title,
                days=str(snapshot.terms.days),
                charge=decimal_ratio(snapshot.charge.amount_minor, 100, 2),
                status=await self.copy.content.get(status_copy_key(value, url)),
            ),
            ViewState(
                route=PAYMENT,
                params=PaymentParams(order_id=value.order.id).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
