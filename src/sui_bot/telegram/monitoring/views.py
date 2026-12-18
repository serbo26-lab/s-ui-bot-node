"""The overview and details distinguish zero, missing data and partial history."""

from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.monitoring.models import Count, MonitoringUnavailable, Period, Snapshot
from sui_bot.monitoring.repository import Monitoring
from sui_bot.navigation.models import ViewState
from sui_bot.quantities import decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

ROUTE = "admin.monitoring"


class MonitorParams(Params):
    period: Period = Period.TODAY
    details: bool = Field(default=False, strict=True, exclude_if=lambda value: not value)


class MonitoringViews:
    def __init__(self, source: Monitoring, copy: SqlCopy) -> None:
        self.source, self.copy = source, copy

    async def count(self, value: Count) -> str:
        if value.value is None:
            return await self.copy.text("monitoring.unknown")
        if value.partial:
            return (await self.copy.fill("monitoring.partial", count=str(value.value))).text
        return str(value.value)

    async def users(self, snapshot: Snapshot) -> RichText:
        value = snapshot.users
        key = (
            "monitoring.users.all"
            if snapshot.window.period == Period.ALL
            else "monitoring.users.period"
        )
        fields = {"total": str(value.total), "unreachable": str(value.unreachable)}
        if snapshot.window.period != Period.ALL:
            fields.update(new=str(value.new), active=str(value.active))
        return await self.copy.fill(key, **fields)

    async def body(self, snapshot: Snapshot, *, details: bool = False) -> RichText:
        counts = {kind.value: await self.count(value) for kind, value in snapshot.events}
        executed = snapshot.executed
        users = await self.users(snapshot)
        return await self.copy.fill(
            "monitoring.detail" if details else "monitoring.body",
            users=users,
            actions=await self.copy.fill(
                "monitoring.actions",
                **{
                    key: counts[key]
                    for key in (
                        "start",
                        "menu",
                        "faq",
                        "connection",
                        "profile",
                        "referrals",
                        "support",
                    )
                },
            ),
            sales=await self.copy.fill(
                "monitoring.sales",
                **{
                    key: counts[key]
                    for key in (
                        "purchase_open",
                        "purchase_preview",
                        "purchase_payment",
                        "renew_open",
                        "renew_preview",
                        "renew_payment",
                        "change_open",
                        "trial_open",
                    )
                },
                purchase_executed=str(executed.purchase),
                renew_executed=str(executed.renew),
                change_executed=str(executed.change),
                trial_issued=await self.count(snapshot.trials_issued),
            ),
            payments=await self.copy.fill(
                "monitoring.settled_with_gross",
                manual=str(executed.manual),
                free=str(executed.free),
                refunds=str(executed.refunds),
                returned=decimal_ratio(executed.amount, 100, 2),
                unknown=str(executed.unknown),
                count=str(snapshot.money.payments),
                amount=decimal_ratio(snapshot.money.order_minor, 100, 2),
                received=decimal_ratio(snapshot.money.received_minor, 100, 2),
                unknown_received=str(snapshot.money.unknown_received),
            ),
            coverage=await self.copy.fill(
                "monitoring.coverage", unknown_dates=str(snapshot.users.unknown_first_seen)
            ),
            updated=await self.copy.format_time(snapshot.window.until, "monitoring.time_format"),
            timezone=snapshot.window.timezone,
        )

    async def build(self, params: MonitorParams) -> Screen:
        try:
            snapshot = await self.source.read(
                params.period, now=datetime.now(UTC), timezone=self.copy.timezone
            )
            body = await self.body(snapshot, details=params.details)
        except MonitoringUnavailable:
            body = await self.copy.content.get("monitoring.unavailable")
        actions: dict[str, dict[str, JsonValue]] = {
            value.value: {"period": value.value} for value in Period
        }
        actions["toggle"] = {"details": not params.details}
        toggle = "monitoring.summary" if params.details else "monitoring.open_detail"
        buttons = []
        for value in Period:
            buttons.append(await controls.button(self.copy, "monitoring.period." + value, value))
        rows: list[tuple[ScreenButton, ...]] = [
            tuple(buttons),
            (await controls.button(self.copy, toggle, "toggle"),),
            (await controls.button(self.copy, "texts.refresh", "refresh"),),
        ]
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.fill(
                "monitoring.title",
                period=await self.copy.text("monitoring.period." + params.period),
            ),
            body,
            ViewState(
                route=ROUTE,
                params=params.model_dump(mode="json"),
                actions={**actions, "refresh": {}},
            ),
            tuple(rows),
        )
