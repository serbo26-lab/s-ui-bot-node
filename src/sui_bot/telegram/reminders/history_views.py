"""Read-only paged histories report confirmed, uncertain and unavailable facts honestly."""

from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.reminders.archive import ArchiveRow
from sui_bot.reminders.history import DeliveryRow, HistoryKind, ReminderHistory, RunRow
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.screens import Screen, ScreenButton

HISTORY_ACTIONS = {"history_" + kind.value: kind for kind in HistoryKind}
DELIVERY_ACTIONS = ("send_check", *HISTORY_ACTIONS, "statistics")
HISTORY = "admin.reminders.history"
STATISTICS = "admin.reminders.statistics"
PREFIX = "reminders.history."
DATE = "access.date_format"


class HistoryParams(Params):
    kind: HistoryKind
    page: int = Field(default=0, strict=True, ge=0)
    text_page: int = Field(default=0, strict=True, ge=0)


class ReminderHistoryViews:
    def __init__(self, copy: SqlCopy, history: ReminderHistory) -> None:
        self.copy, self.history = copy, history

    async def delivery(self, row: DeliveryRow) -> RichText:
        generation, job = row.generation, row.job
        return await self.copy.fill(
            PREFIX + "row",
            id=str(generation.id),
            name=generation.item.target.name,
            tgid=user_reference(generation.item.target.telegram_id),
            stage=await self.copy.text("reminders.stage." + generation.item.stage),
            phase=await self.copy.text(PREFIX + "phase." + job.phase),
            prepared=await self.copy.format_time(generation.prepared_at, DATE),
            code=await self.copy.text(PREFIX + "invalidated")
            if generation.invalidated
            else (job.outcome_code or await self.copy.text("access.unknown")),
            completed=str(job.completed_steps),
            total=str(job.total_steps),
        )

    async def run(self, row: RunRow) -> RichText:
        unknown = await self.copy.text("access.unknown")
        return await self.copy.fill(
            PREFIX + "run",
            id=str(row.id),
            source=await self.copy.text(PREFIX + "source." + row.source),
            phase=await self.copy.text(PREFIX + "run_phase." + row.phase),
            requested=await self.copy.format_time(from_timestamp(row.requested_at), DATE),
            candidates=str(row.candidates) if row.candidates is not None else unknown,
            rejected=str(row.rejected),
            deliveries=str(row.deliveries),
            code=row.error_code or unknown,
        )

    async def archived(self, row: ArchiveRow) -> RichText:
        state = "run"
        if row.kind == "delivery":
            state = "sent" if row.details.get("delivery_status") == "sent" else "other"
        return await self.copy.fill(
            PREFIX + "archive_row",
            id=str(row.legacy_id),
            time=await self.copy.format_time(from_timestamp(row.observed_at), DATE),
            state=await self.copy.text(PREFIX + "archive." + state),
            client=str(row.details.get("client_name") or ""),
        )

    async def frame(self, params: HistoryParams) -> Screen:
        history = await self.history.page(params.kind, params.page)
        entries = [await self.delivery(row) for row in history.deliveries]
        entries.extend([await self.run(row) for row in history.runs])
        entries.extend([await self.archived(row) for row in history.archived])
        body = await self.copy.content.get(PREFIX + "empty")
        join = await self.copy.content.get("reminders.join")
        for index, value in enumerate(entries):
            body = render(join, {"left": body, "right": value}) if index else value
        parts = split(body, 2900) or (RichText(""),)
        text_page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        arrows = []
        for action, page in (("previous", history.page - 1), ("next", history.page + 1)):
            if 0 <= page < history.pages:
                actions[action] = {"page": page, "text_page": 0}
                arrows.append(await controls.button(self.copy, "reminders." + action, action))
        if arrows:
            rows.append(tuple(arrows))
        await controls.text_pages(self.copy, text_page, len(parts), actions, rows, prefix="catalog")
        rows.append((await controls.button(self.copy, "reminders.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get(PREFIX + params.kind),
            await self.copy.fill(
                PREFIX + "body",
                total=str(history.total),
                page=str(history.page + 1),
                pages=str(history.pages),
                entries=parts[text_page],
            ),
            ViewState(
                route=HISTORY,
                params=params.model_copy(
                    update={"page": history.page, "text_page": text_page}
                ).model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )

    async def statistics(self) -> Screen:
        counts = await self.history.counts()
        rows: list[tuple[ScreenButton, ...]] = [
            (await controls.button(self.copy, "reminders.refresh", "refresh"),)
        ]
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get(PREFIX + "statistics"),
            await self.copy.fill(
                PREFIX + "counts", **{key: str(value) for key, value in counts.items()}
            ),
            ViewState(route=STATISTICS, actions={"refresh": {}}),
            tuple(rows),
        )
