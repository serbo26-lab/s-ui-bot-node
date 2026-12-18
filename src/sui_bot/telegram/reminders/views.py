"""Current eight-row queues retain full names, native links and explicit read errors."""

from collections.abc import Callable
from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.content.splitting import split
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import ViewState
from sui_bot.reminders.models import Kind, QueueItem
from sui_bot.reminders.queue import QueueSnapshot, ReminderQueue
from sui_bot.reminders.settings import ReminderSettings, SettingsSnapshot, SettingsUnavailable
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.reminders.params import HOME, QUEUE, QueueParams
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.trials.models import TrialUnavailable

KIND_LABEL = "reminders.kind."
DATE_FORMAT = "access.date_format"


class ReminderViews:
    def __init__(
        self,
        copy: SqlCopy,
        settings: ReminderSettings,
        queue: ReminderQueue | None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.copy, self.settings, self.queue, self.clock = copy, settings, queue, clock

    async def observation(self) -> tuple[SettingsSnapshot, QueueSnapshot]:
        if self.queue is None:
            raise SettingsUnavailable()
        settings = await self.settings.read()
        queue = await self.queue.read(settings.policy, now=self.clock())
        if await self.settings.read() != settings:
            raise SettingsUnavailable()
        return settings, queue

    async def frame(self, params: QueueParams | None, *, back: bool) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        selected = params
        try:
            settings, queue = await self.observation()
        except PanelError, SettingsUnavailable, CatalogChanged, TrialUnavailable:
            body = await self.copy.content.get("reminders.unavailable")
        else:
            if params is None:
                body = await self.summary(settings, queue)
            else:
                body, selected = await self.queue_body(queue, params, actions, rows)
        if params is None:
            for action in (
                "send_check",
                "history_sent",
                "history_errors",
                "history_runs",
                "history_archive",
                "statistics",
            ):
                actions[action] = {}
                rows.append((await controls.button(self.copy, "reminders.open." + action, action),))
            actions["settings"] = {}
            rows.append((await controls.button(self.copy, "reminders.policy.open", "settings"),))
            actions["templates"] = {}
            rows.append(
                (await controls.button(self.copy, "reminders.templates.open", "templates"),)
            )
            for kind in Kind:
                action = "queue_" + kind.value
                actions[action] = {"kind": kind.value}
                rows.append((await controls.button(self.copy, KIND_LABEL + kind, action),))
        rows.append((await controls.button(self.copy, "reminders.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("reminders.title"),
            body,
            ViewState(
                route=QUEUE if selected else HOME,
                params=selected.model_dump(mode="json") if selected else {},
                actions=actions,
            ),
            tuple(rows),
        )

    async def summary(self, settings: SettingsSnapshot, queue: QueueSnapshot) -> RichText:
        return await self.copy.fill(
            "reminders.summary",
            paid=str(sum(row.target.kind == Kind.PAID for row in queue.rows)),
            trial=str(sum(row.target.kind == Kind.TRIAL for row in queue.rows)),
            paid_state=await self.copy.text(
                "information.enabled" if settings.policy.paid else "information.disabled"
            ),
            trial_state=await self.copy.text(
                "information.enabled" if settings.policy.trial else "information.disabled"
            ),
            observed=await self.copy.format_time(queue.observed_at, DATE_FORMAT),
        )

    async def item(self, row: QueueItem) -> RichText:
        try:
            expiry = await self.copy.format_time(
                datetime.fromtimestamp(row.target.expiry, UTC), DATE_FORMAT
            )
        except ValueError, OverflowError, OSError:
            expiry = await self.copy.text("access.unknown")
        return await self.copy.fill(
            "reminders.row",
            name=row.target.name,
            tgid=user_reference(row.target.telegram_id),
            expiry=expiry,
            kind=await self.copy.text(KIND_LABEL + row.target.kind),
            stage=await self.copy.text("reminders.stage." + row.stage),
            notice=await self.copy.content.get("reminders.informational")
            if row.informational
            else RichText(""),
        )

    async def queue_body(
        self,
        queue: QueueSnapshot,
        params: QueueParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> tuple[RichText, QueueParams]:
        filtered = [row for row in queue.rows if row.target.kind == params.kind]
        pages = max(1, (len(filtered) + 7) // 8)
        page = min(params.page, pages - 1)
        value = await self.copy.content.get("reminders.empty")
        join = await self.copy.content.get("reminders.join")
        for index, row in enumerate(filtered[page * 8 : (page + 1) * 8]):
            item = await self.item(row)
            value = render(join, {"left": value, "right": item}) if index else item
        body = await self.copy.fill(
            "reminders.queue",
            kind=await self.copy.text(KIND_LABEL + params.kind),
            page=str(page + 1),
            pages=str(pages),
            count=str(len(filtered)),
            entries=value,
            observed=await self.copy.format_time(queue.observed_at, DATE_FORMAT),
        )
        parts = split(body, 3000) or (RichText(""),)
        text_page = min(params.text_page, len(parts) - 1)
        paging = []
        for action, target in (("previous", page - 1), ("next", page + 1)):
            if 0 <= target < pages:
                actions[action] = {"page": target, "text_page": 0}
                paging.append(await controls.button(self.copy, "reminders." + action, action))
        if paging:
            rows.append(tuple(paging))
        await controls.text_pages(self.copy, text_page, len(parts), actions, rows, prefix="catalog")
        return parts[text_page], params.model_copy(update={"page": page, "text_page": text_page})
