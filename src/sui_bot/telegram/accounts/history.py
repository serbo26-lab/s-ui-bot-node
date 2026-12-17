"""Financial and access facts share one projection for customer and staff."""

from datetime import UTC, datetime

import aiosqlite
from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.identifiers import Positive
from sui_bot.navigation.models import ViewState
from sui_bot.orders.application.manual import eligible
from sui_bot.orders.checkout.payment import can_request
from sui_bot.orders.models import NativeOrderSnapshot, RequestKey
from sui_bot.payments.reading.history import History, Mode, Record
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.payments.reading.timeline import events
from sui_bot.quantities import decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.checkout_views import payment_url, status_key
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

HISTORY_PREFIX = "history."

DIRECTORY = "customer.payments"
REGISTRY = "admin.payments"
ENTRY = "customer.payment_record"
STAFF_ENTRY = "admin.payment_record"
CONFIRM = "admin.fulfillment"
DATE = "admin.profile.date_format"
TIMELINE = "admin.payment_events"
DETAIL = "admin.payment_info"
SEARCH = "admin.payments.search"
RECOVER = "admin.payment.recover"
UNKNOWN_COPY = "admin.profile.unknown"
ABANDON = "admin.payment_abandon"


class Position(Params):
    mode: Mode = Mode.ALL
    owner: Positive | None = None
    order_id: RequestKey | None = None
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


class Selected(Params):
    order_id: RequestKey


class Events(Selected):
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


def retryable(value: FinancialOrder) -> bool:
    if value.refunded_before_service:
        return False
    if value.adjustment and value.adjustment.state == "full" and not value.application:
        return False
    return bool(
        (
            value.receipt
            or value.manual_at
            or (value.reviewed_change and not value.order.snapshot.charge.amount_minor)
        )
        and (not value.application or value.application.phase != "applied")
        and isinstance(value.order.snapshot, NativeOrderSnapshot)
    )


def rub(minor: int) -> str:
    return decimal_ratio(minor, 100, 2)


def record_route(staff: bool, confirm: bool, abandon: bool) -> tuple[str, str]:
    if abandon:
        return "history.abandon_confirm", ABANDON
    if confirm:
        return "history.confirm", CONFIRM
    return "checkout.order", STAFF_ENTRY if staff else ENTRY


class PaymentViews:
    def __init__(
        self, history: History, copy: SqlCopy, *, manual: bool, recovery: bool = False
    ) -> None:
        self.recovery = recovery
        self.history, self.copy, self.manual = history, copy, manual

    async def filters(
        self, actions: dict[str, dict[str, JsonValue]], rows: list[tuple[ScreenButton, ...]]
    ) -> None:
        for pair in (
            (Mode.ALL, Mode.AWAITING),
            (Mode.APPLIED, Mode.CLOSED),
            (Mode.PROBLEMS, Mode.REFUNDS),
        ):
            buttons = []
            for mode in pair:
                action = "filter_" + mode
                actions[action] = {"mode": mode.value, "page": 0}
                buttons.append(await controls.button(self.copy, "history.filter." + mode, action))
            rows.append(tuple(buttons))
        actions["search"] = {}
        rows.append((await controls.button(self.copy, "history.search.title", "search"),))

    async def directory(self, actor: int, staff: bool, position: Position) -> Screen:
        result = await self.history.page(
            actor,
            staff=staff,
            page=position.page,
            mode=position.mode,
            owner=position.owner,
            order_id=position.order_id,
        )
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        if staff:
            await self.filters(actions, rows)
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
            self.copy, position.page, result.count, actions, rows, prefix=HISTORY_PREFIX
        )
        rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        body = (
            await self.copy.fill(
                "history.list", page=str(position.page + 1), total=str(result.count)
            )
            if result.records
            else await self.copy.content.get("history.empty")
        )
        if staff:
            scope = "#" + position.order_id if position.order_id else str(position.owner or "")
            body = await self.copy.fill(
                "history.scope",
                body=body,
                scope=scope,
                mode=await self.copy.text("history.filter." + position.mode),
            )
        return Screen(
            await self.copy.content.get("admin.payments" if staff else "account.payments"),
            body,
            ViewState(
                route=REGISTRY if staff else DIRECTORY,
                params=position.model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    def staff_actions(self, value: FinancialOrder) -> list[tuple[str, str]]:
        options = [("profile", "admin.profile.title")]
        if self.manual and eligible(value):
            options.append(("manual", "history.manual"))
        options.extend([("details", "history.details"), ("events", "history.events")])
        if self.manual and retryable(value):
            options.append(("retry", "history.readback" if value.application else "history.retry"))
        if value.knowledge == "outcome_unknown" and self.recovery:
            options.append(("recover", "recovery.search.title"))
        if can_request(value):
            options.append(("abandon", "history.abandon"))
        return options

    async def record(
        self, item: Record, staff: bool, *, confirm: bool = False, abandon: bool = False
    ) -> Screen:
        value = item.value
        url = payment_url(value, datetime.now(UTC))
        rows: list[tuple[ScreenButton, ...]] = []
        title, route = record_route(staff, confirm, abandon)
        if confirm or abandon:
            options = [("save", "history.save")]
        else:
            options = self.staff_actions(value) if staff else []
            if value.reference:
                options.append(("check", "history.check"))
        for action, label in options:
            rows.append((await controls.button(self.copy, label, action),))
        actions: dict[str, dict[str, JsonValue]] = {action: {} for action, _ in options}
        if not (confirm or abandon):
            if url:
                rows.append((ScreenButton(await self.copy.text("checkout.pay"), url=url),))
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        detail = await self.order_detail(item, staff, url)
        if staff:
            detail = await self.staff_detail(item, detail)
        return Screen(
            await self.copy.content.get(title),
            await self.adjusted(value, detail, staff),
            ViewState(
                route=route, params=Selected(order_id=value.order.id).model_dump(), actions=actions
            ),
            tuple(rows),
        )

    async def order_detail(self, item: Record, staff: bool, url: str | None) -> RichText:
        value = item.value
        order = value.order
        terms = order.snapshot
        missing = await self.copy.text(UNKNOWN_COPY)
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
        return await self.copy.fill(
            "history.detail",
            actor=str(item.owner),
            order=order.id,
            date=await self.copy.format_time(order.created_at, DATE),
            kind=await self.copy.text(HISTORY_PREFIX + terms.kind),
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

    async def staff_detail(self, item: Record, detail: RichText) -> RichText:
        value = item.value
        terms = value.order.snapshot
        missing = await self.copy.text(UNKNOWN_COPY)
        target = terms.target if isinstance(terms, NativeOrderSnapshot) else None
        client = value.application
        name = target.client_name if target else None
        return await self.copy.fill(
            "history.staff",
            body=detail,
            username="@" + item.username if item.username else missing,
            source=item.source_title or missing,
            name=client.target.name if client else name or missing,
            client=str(
                (client.client_id if client else None)
                or (target.client_id if target else None)
                or missing
            ),
            received=rub(value.receipt.evidence.received_amount_minor)
            if value.receipt
            else missing,
        )

    async def adjusted(self, value: FinancialOrder, detail: RichText, staff: bool) -> RichText:
        order = value.order
        if value.adjustment:
            adjustment = value.adjustment
            detail = await self.copy.fill(
                "history.adjustment",
                body=detail,
                state=await self.copy.text("refund." + adjustment.state),
                total=rub(adjustment.cumulative),
                date=await self.copy.format_time(adjustment.observed_at, DATE),
            )
            if adjustment.state == "full" and staff and not value.refunded_before_service:
                async with (
                    self.copy.content.database.connect() as conn,
                    conn.execute(
                        "SELECT phase FROM service_corrections WHERE order_id=?", (order.id,)
                    ) as cur,
                ):
                    correction = await cur.fetchone()
                detail = await self.copy.fill(
                    "history.correction",
                    body=detail,
                    state=await self.copy.text(
                        "correction." + (correction[0] if correction else "pending")
                    ),
                )
        return detail

    async def details(self, conn: aiosqlite.Connection, value: FinancialOrder) -> RichText:
        order = value.order
        missing = await self.copy.text(UNKNOWN_COPY)
        from sui_bot.storage.timestamps import from_timestamp

        async with conn.execute(
            "SELECT state,finished_at FROM delivery_notices WHERE order_id=?", (order.id,)
        ) as cur:
            notice = await cur.fetchone()

        async def date(stamp: datetime | None) -> str:
            return await self.copy.format_time(stamp, DATE) if stamp else missing

        terms = order.snapshot.terms
        delivery = missing
        if notice:
            delivered = from_timestamp(notice[1]) if notice[1] else None
            delivery = notice[0] + " " + await date(delivered)
        return await self.copy.fill(
            "history.info_body",
            order=order.id,
            days=str(terms.days),
            quota=str(terms.quota_bytes)
            if terms.quota_bytes
            else await self.copy.text("history.no_limit"),
            reset=str(terms.reset_days)
            if terms.auto_reset
            else await self.copy.text("history.off"),
            phase=str(value.creation.phase if value.creation else value.knowledge),
            created=await date(order.created_at),
            paid=await date(value.receipt.verified_at if value.receipt else None),
            applied=await date(value.application.observed_at if value.application else None),
            notice=delivery,
            closed=await date(value.closure.closed_at if value.closure else None),
            checked=await date(
                value.last_reconciliation.observed_at if value.last_reconciliation else None
            ),
            link=await self.copy.text(
                "history.link_yes" if payment_url(value, datetime.now(UTC)) else "history.link_no"
            ),
        )

    async def more(self, item: Record, page: int | None) -> Screen:
        value = item.value
        order = value.order
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        async with self.history.db.connect() as conn:
            await conn.execute("BEGIN")
            if page is not None:
                timeline, count = await events(conn, order.id, page)
                lines = []
                for event in timeline:
                    line = await self.copy.fill(
                        "history.event",
                        time=await self.copy.format_time(event.at, DATE),
                        kind=await self.copy.text("history.event." + event.kind),
                        code=event.code or "",
                    )
                    lines.append(line.text)
                text = await self.copy.fill(
                    "history.events_page",
                    page=str(page + 1),
                    total=str(count),
                    items="\n".join(lines),
                )
                await controls.pages(self.copy, page, count, actions, rows, prefix=HISTORY_PREFIX)
                state = ViewState(
                    route=TIMELINE,
                    params=Events(order_id=order.id, page=page).model_dump(),
                    actions=actions,
                )
            else:
                text = await self.details(conn, value)
                state = ViewState(
                    route=DETAIL, params=Selected(order_id=order.id).model_dump(), actions={}
                )
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get(
                "history.events" if page is not None else "history.details"
            ),
            text,
            state,
            tuple(rows),
        )
