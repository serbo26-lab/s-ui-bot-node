"""Financial and access facts share one projection for customer and staff."""

from datetime import UTC, datetime

import aiosqlite
from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.identifiers import Positive
from sui_bot.migration.exchange import Key
from sui_bot.navigation.models import ViewState
from sui_bot.orders.application.manual import eligible
from sui_bot.orders.checkout.payment import can_request
from sui_bot.orders.models import NativeOrderSnapshot, RequestKey
from sui_bot.payments.reading.archive import ArchivedRecord
from sui_bot.payments.reading.history import History, Mode, Record
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.payments.reading.timeline import events
from sui_bot.payments.reconciliation.models import ReadAttempt
from sui_bot.payments.recovery.models import RecoveryObservation
from sui_bot.quantities import decimal_ratio
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.checkout_views import payment_url, status_copy_key, status_key
from sui_bot.telegram.catalog.period_values import quota_label
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

HISTORY_PREFIX = "history."

DIRECTORY = "customer.payments"
REGISTRY = "admin.payments"
ENTRY = "customer.payment_record"
STAFF_ENTRY = "admin.payment_record"
CONFIRM = "admin.fulfillment"
RESUME = "admin.paid_resume"
DATE = "admin.profile.date_format"
TIMELINE = "admin.payment_events"
DETAIL = "admin.payment_info"
SEARCH = "admin.payments.search"
RECOVER = "admin.payment.recover"
UNKNOWN_COPY = "admin.profile.unknown"
HISTORY_STATUS = "history.status."
ABANDON = "admin.payment_abandon"
CUSTOMER_ABANDON = "customer.payment_abandon"
ARCHIVE = "customer.payment_archive"
STAFF_ARCHIVE = "admin.payment_archive"


class Position(Params):
    mode: Mode = Mode.ALL
    owner: Positive | None = None
    order_id: RequestKey | None = None
    number: str | None = Field(default=None, pattern=r"^[a-f0-9]{1,32}$")
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


class Selected(Params):
    order_id: RequestKey


class ArchiveSelected(Params):
    legacy_id: Key
    page: int = Field(default=0, strict=True, ge=0)


class Events(Selected):
    page: int = Field(default=0, strict=True, ge=0, le=1_000_000)


def latest_check(value: FinancialOrder) -> ReadAttempt | RecoveryObservation | None:
    """The operator can verify a payment more recently than the background worker."""
    automatic, manual = value.last_reconciliation, value.last_recovery
    if manual and (not automatic or manual.observed_at >= automatic.observed_at):
        return manual
    return automatic


def retryable(value: FinancialOrder) -> bool:
    if value.application and not value.application.can_readback:
        return False
    if value.refunded_before_service or value.expired_change:
        return False
    if not value.application and (
        value.settlement_review or (value.adjustment and value.adjustment.state == "full")
    ):
        return False
    return (
        value.receipt is not None
        and (value.application is None or value.application.phase != "applied")
        and isinstance(value.order.snapshot, NativeOrderSnapshot)
    )


def rub(minor: int) -> str:
    return decimal_ratio(minor, 100, 2)


def can_close_invoice(value: FinancialOrder) -> bool:
    return can_request(value) or bool(
        value.reference
        and value.held
        and not value.dismissed
        and not value.settlement_review
        and not (value.receipt or value.manual_at or value.closure or value.adjustment)
    )


def record_route(staff: bool, confirm: bool, abandon: bool) -> tuple[str, str]:
    if abandon:
        if staff:
            return "history.abandon_confirm", ABANDON
        return "history.customer_abandon_confirm", CUSTOMER_ABANDON
    if confirm:
        return "history.confirm", CONFIRM
    return "checkout.order", STAFF_ENTRY if staff else ENTRY


def payment_summary(
    record: Record | ArchivedRecord, now: datetime
) -> tuple[str, str, str, int | None]:
    if isinstance(record, ArchivedRecord):
        order = record.order
        amount = order.charge.amount_minor if order.charge else order.verified_minor
        return order.id, order.kind, record.status, amount
    snapshot = record.value.order.snapshot
    status = status_key(record.value, payment_url(record.value, now))
    return record.value.order.id[:8], snapshot.kind, status, snapshot.charge.amount_minor


async def amount_fields(copy: SqlCopy, amount: int | None, stars: int | None) -> dict[str, str]:
    if stars is not None:
        text, currency = str(stars), await copy.text("history.currency.stars")
    elif amount is not None:
        text, currency = rub(amount), await copy.text("history.currency.rub")
    else:
        text, currency = await copy.text(UNKNOWN_COPY), ""
    return {"amount": text, "currency": currency, "display_amount": f"{text} {currency}".rstrip()}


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

    async def _staff_scope(self, position: Position, body: RichText) -> RichText:
        filter_number = position.order_id or position.number
        scope = "#" + filter_number if filter_number else str(position.owner or "")
        return await self.copy.fill(
            "history.scope",
            body=body,
            scope=scope,
            mode=await self.copy.text("history.filter." + position.mode),
        )

    async def directory(self, actor: int, staff: bool, position: Position) -> Screen:
        result = await self.history.page(
            actor,
            staff=staff,
            page=position.page,
            mode=position.mode,
            owner=position.owner,
            order_id=position.order_id,
            number=position.number,
        )
        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {}
        if staff:
            await self.filters(actions, rows)
        now = datetime.now(UTC)
        for index, record in enumerate(result.records):
            name = f"order_{index}"
            number, kind, status, amount = payment_summary(record, now)
            actions[name] = (
                {"legacy_id": record.order.id}
                if isinstance(record, ArchivedRecord)
                else {"order_id": record.value.order.id}
            )
            label = await self.copy.fill(
                "history.row_currency",
                number=number,
                kind=await self.copy.text(HISTORY_PREFIX + kind),
                status=await self.copy.text(HISTORY_STATUS + status),
                **await amount_fields(
                    self.copy,
                    amount,
                    record.order.stars if isinstance(record, ArchivedRecord) else None,
                ),
            )
            rows.append((ScreenButton(label.text, name),))
        await controls.pages(
            self.copy, position.page, result.count, actions, rows, prefix=HISTORY_PREFIX
        )
        if staff or result.records:
            actions["refresh"] = {}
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
            body = await self._staff_scope(position, body)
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

    async def archived(self, item: ArchivedRecord, staff: bool, page: int = 0) -> Screen:
        order = item.order
        missing = await self.copy.text(UNKNOWN_COPY)

        async def date(stamp: datetime | None) -> str:
            return await self.copy.format_time(stamp, DATE) if stamp else missing

        rows: list[tuple[ScreenButton, ...]] = []
        actions: dict[str, dict[str, JsonValue]] = {}
        if staff:
            rows.append((await controls.button(self.copy, "admin.profile.title", "profile"),))
            actions["profile"] = {}
        selected = min(page, max(0, (len(order.events) - 1) // 8)) if staff else 0
        if staff:
            await controls.pages(
                self.copy,
                selected,
                (len(order.events) + 7) // 8,
                actions,
                rows,
                prefix=HISTORY_PREFIX,
            )
        await controls.tail(self.copy, rows, back=True)
        amount = order.charge.amount_minor if order.charge else order.verified_minor
        refund = await amount_fields(self.copy, order.refunded_minor, None)
        body = await self.copy.fill(
            "history.archive_currency",
            number=order.id,
            title=item.title,
            kind=await self.copy.text(HISTORY_PREFIX + order.kind),
            created=await date(order.created),
            paid=await date(order.verified_at),
            applied=await date(order.applied_at),
            **await amount_fields(self.copy, amount, order.stars),
            refunded=refund["amount"],
            display_refund=refund["display_amount"],
            status=await self.copy.text(HISTORY_STATUS + item.status),
        )
        if staff and order.events:
            lines = [
                (
                    await self.copy.fill(
                        "history.legacy_event", date=await date(event.at), kind=event.kind
                    )
                ).text
                for event in reversed(
                    order.events[-(selected + 1) * 8 : len(order.events) - selected * 8]
                )
            ]
            body = await self.copy.fill("history.legacy_events", body=body, events="\n".join(lines))
        return Screen(
            await self.copy.content.get("history.archive_title"),
            body,
            ViewState(
                route=STAFF_ARCHIVE if staff else ARCHIVE,
                params=ArchiveSelected(legacy_id=order.id, page=selected).model_dump(),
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
        if can_close_invoice(value):
            options.append(("abandon", "history.abandon"))
        return options

    def record_actions(
        self, value: FinancialOrder, staff: bool, confirm: bool, abandon: bool
    ) -> list[tuple[str, str]]:
        if abandon:
            return [("save", "history.close_confirm")]
        if confirm:
            return [("save", "history.save")]
        options = self.staff_actions(value) if staff else []
        if not staff and can_close_invoice(value):
            options.append(("abandon", "history.abandon"))
        if value.reference and (
            staff or not value.application or value.application.phase != "applied"
        ):
            options.append(("check", "history.check"))
        return options

    async def record(
        self, item: Record, staff: bool, *, confirm: bool = False, abandon: bool = False
    ) -> Screen:
        value = item.value
        url = payment_url(value, datetime.now(UTC))
        rows: list[tuple[ScreenButton, ...]] = []
        title, route = record_route(staff, confirm, abandon)
        options = self.record_actions(value, staff, confirm, abandon)
        for action, label in options:
            rows.append((await controls.button(self.copy, label, action),))
        actions: dict[str, dict[str, JsonValue]] = {action: {} for action, _ in options}
        if not (confirm or abandon):
            if url:
                rows.append((await controls.payment_link(self.copy, url),))
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "catalog.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        detail = await self.order_detail(item, staff, url)
        if abandon and value.reference is not None:
            title = "history.customer_abandon_confirm"
            detail = await self.copy.fill("history.close_issued", body=detail)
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

    async def resume(self, item: Record, revision: str) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "history.resume", "save"),)
        ]
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get("history.resume_notice"),
            await self.staff_detail(item, await self.order_detail(item, True, None)),
            ViewState(
                route=RESUME,
                params=Selected(order_id=item.value.order.id).model_dump(),
                actions={"save": {"revision": revision}},
            ),
            tuple(rows),
        )

    async def order_detail(self, item: Record, staff: bool, url: str | None) -> RichText:
        value = item.value
        order = value.order
        terms = order.snapshot
        missing = await self.copy.text(UNKNOWN_COPY)
        last = latest_check(value)
        provider = last.evidence.provider_status if last and last.evidence else missing
        money = (
            await self.copy.format_time(value.receipt.verified_at, DATE)
            if value.receipt
            else missing
        )
        manual = await self.copy.format_time(value.manual_at, DATE) if value.manual_at else missing
        status = await self.copy.content.get(status_copy_key(value, url))
        if not staff:
            applied = value.application.observed_at if value.application else None
            return await self.copy.fill(
                "history.customer_detail",
                order=order.id,
                date=await self.copy.format_time(order.created_at, DATE),
                kind=await self.copy.text(HISTORY_PREFIX + terms.kind),
                title=terms.metadata.title,
                days=str(terms.terms.days),
                base=rub(terms.charge.base_minor),
                amount=rub(terms.charge.amount_minor),
                discount=rub(terms.charge.discount_minor),
                money=money,
                applied=await self.copy.format_time(applied, DATE) if applied else missing,
                status=status,
            )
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
            status=status,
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
            delivery = await self.copy.text("history.notice." + notice[0])
            if delivered is not None:
                delivery += ", " + await date(delivered)
        reset = await self.copy.text("catalog.period.reset_off")
        if terms.auto_reset:
            reset = (
                await self.copy.fill("catalog.period.reset_every", days=str(terms.reset_days))
            ).text
        last = latest_check(value)
        return await self.copy.fill(
            "history.info_readable",
            order=order.id,
            days=str(terms.days),
            quota=await quota_label(self.copy, terms.quota_bytes or 0),
            reset=reset,
            phase=await self.copy.text(
                HISTORY_STATUS + status_key(value, payment_url(value, datetime.now(UTC)))
            ),
            created=await date(order.created_at),
            paid=await date(value.receipt.verified_at if value.receipt else None),
            applied=await date(value.application.observed_at if value.application else None),
            notice=delivery,
            closed=await date(value.closure.closed_at if value.closure else None),
            checked=await date(last.observed_at if last else None),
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
