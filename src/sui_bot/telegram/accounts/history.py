"""Financial and access facts share one projection for customer and staff."""

from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.navigation.models import ViewState
from sui_bot.orders.application.manual import eligible
from sui_bot.orders.models import RequestKey
from sui_bot.payments.reading.history import History, Record
from sui_bot.quantities import decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.checkout_views import payment_url, status_key
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

DIRECTORY = "customer.payments"
REGISTRY = "admin.payments"
ENTRY = "customer.payment_record"
STAFF_ENTRY = "admin.payment_record"
CONFIRM = "admin.fulfillment"
DATE = "admin.profile.date_format"


class Position(Params):
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


class Selected(Params):
    order_id: RequestKey


def rub(minor: int) -> str:
    return decimal_ratio(minor, 100, 2)


class PaymentViews:
    def __init__(self, history: History, copy: SqlCopy, *, manual: bool) -> None:
        self.history, self.copy, self.manual = history, copy, manual

    async def directory(self, actor: int, staff: bool, position: Position) -> Screen:
        result = await self.history.page(actor, staff=staff, page=position.page)
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        for index, record in enumerate(result.records):
            order = record.value.order
            name = f"order_{index}"
            actions[name] = {"order_id": order.id}
            label = await self.copy.fill(
                "history.row",
                date=await self.copy.format_time(order.created_at, DATE),
                owner=str(record.owner) if staff else order.snapshot.metadata.title,
                amount=rub(order.snapshot.charge.amount_minor),
            )
            rows.append((ScreenButton(label.text, name),))
        await controls.pages(
            self.copy, position.page, result.count, actions, rows, prefix="history."
        )
        rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get("admin.payments" if staff else "account.payments"),
            await self.copy.fill(
                "history.list", page=str(position.page + 1), total=str(result.count)
            )
            if result.records
            else await self.copy.content.get("history.empty"),
            ViewState(
                route=REGISTRY if staff else DIRECTORY,
                params=position.model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def record(self, item: Record, staff: bool, *, confirm: bool = False) -> Screen:
        value = item.value
        order = value.order
        terms = order.snapshot
        url = payment_url(value, datetime.now(UTC))
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if confirm:
            actions["save"] = {}
            rows.append((await controls.button(self.copy, "history.save", "save"),))
        else:
            if staff:
                actions["profile"] = {}
                rows.append((await controls.button(self.copy, "admin.profile.title", "profile"),))
                if self.manual and eligible(value):
                    actions["manual"] = {}
                    rows.append((await controls.button(self.copy, "history.manual", "manual"),))
            elif url:
                rows.append((ScreenButton(await self.copy.text("checkout.pay"), url=url),))
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        missing = await self.copy.text("admin.profile.unknown")
        last = value.last_reconciliation
        provider = last.evidence.provider_status if last and last.evidence else missing
        money = (
            await self.copy.format_time(value.receipt.verified_at, DATE)
            if value.receipt
            else missing
        )
        manual = await self.copy.format_time(value.manual_at, DATE) if value.manual_at else missing
        if staff and value.manual_actor is not None:
            manual = (
                await self.copy.fill("history.author", date=manual, actor=str(value.manual_actor))
            ).text
        detail = await self.copy.fill(
            "history.detail",
            actor=str(item.owner),
            order=order.id,
            date=await self.copy.format_time(order.created_at, DATE),
            kind=await self.copy.text("history." + terms.kind),
            title=terms.metadata.title,
            days=str(terms.terms.days),
            base=rub(terms.charge.base_minor),
            amount=rub(terms.charge.amount_minor),
            discount=rub(terms.charge.discount_minor),
            transaction=str(value.reference.expected.transaction_id)
            if value.reference
            else missing,
            provider=provider,
            money=money,
            manual=manual,
            status=await self.copy.content.get("checkout.status." + status_key(value, url)),
        )
        if value.adjustment:
            adjustment = value.adjustment
            detail = await self.copy.fill(
                "history.adjustment",
                body=detail,
                state=await self.copy.text("refund." + adjustment.state),
                total=rub(adjustment.cumulative),
                date=await self.copy.format_time(adjustment.observed_at, DATE),
            )
        return Screen(
            await self.copy.content.get("history.confirm" if confirm else "checkout.order"),
            detail,
            ViewState(
                route=CONFIRM if confirm else STAFF_ENTRY if staff else ENTRY,
                params=Selected(order_id=order.id).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
