"""Read-only trial inheritance preview; no eligibility bypass or native save."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from pydantic import Field, JsonValue

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.catalog.periods.values import PeriodValues
from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.navigation.models import ViewState
from sui_bot.storage.database import Database
from sui_bot.telegram import controls
from sui_bot.telegram.catalog.period_values import period_fields
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.trials.views import TrialViews
from sui_bot.trials import basis, store
from sui_bot.trials.models import TrialUnavailable
from sui_bot.trials.reading import TrialReads
from sui_bot.trials.retention import inventory

PREVIEW = "admin.trial.preview"


class PreviewParams(Params):
    text_page: int = Field(default=0, strict=True, ge=0)


class TrialBasisViews:
    def __init__(
        self,
        database: Database,
        copy: SqlCopy,
        panel: NativePanelClient | None,
        panel_key: str | None,
        group_facts: Callable[[NativeGroupFacts], Awaitable[RichText]],
    ) -> None:
        self.database, self.copy = database, copy
        self.panel, self.panel_key, self.group_facts = panel, panel_key, group_facts

    async def body(self) -> RichText:
        if self.panel_key is None or self.panel is None:
            return await self.copy.content.get("trial.admin.basis_unavailable")
        try:
            async with self.database.connect() as connection:
                await connection.execute("BEGIN")
                config = await store.settings(connection)
                selected = await basis.select(connection, self.panel_key)
            source = store.source_json(config, selected)
            group = await verified_group(
                self.panel, self.panel_key, selected.binding.group_name, self.database, "trial"
            )
            async with self.database.connect() as connection:
                await connection.execute("BEGIN")
                refreshed = await store.settings(connection)
                latest = await basis.select(connection, self.panel_key)
            if source != store.source_json(refreshed, latest):
                raise TrialUnavailable()
            fields = await period_fields(self.copy, PeriodValues.from_period(selected.period))
            text = await self.copy.fill(
                "trial.admin.basis",
                preview=await TrialViews(self.copy).preview_body(config, selected),
                period_days=fields["days"],
                price=fields["price"],
                reset=fields["reset"],
                facts=await self.group_facts(group),
            )
            info = await inventory(
                TrialReads(self.database, self.panel, self.panel_key), datetime.now(UTC)
            )
            return await self.copy.fill(
                "trial.admin.retention_impact",
                body=text,
                current=str(info.retained),
                pending=str(info.tasks),
                eligible=str(info.eligible),
                protected=str(info.guarded),
                mode=await self.copy.text(
                    "trial.admin.auto_cleanup"
                    if getattr(self.panel.settings, "conditional_client_writes", False)
                    else "trial.admin.manual_cleanup"
                ),
            )
        except TrialUnavailable, CatalogUnavailable, GroupUnavailable, PanelError:
            return await self.copy.content.get("trial.admin.basis_unavailable")

    async def frame(self, params: PreviewParams) -> Screen:
        parts = split(await self.body(), 2600) or (RichText(""),)
        page = min(params.text_page, len(parts) - 1)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix="catalog")
        rows.append((await controls.button(self.copy, "trial.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=True)
        return Screen(
            await self.copy.content.get("trial.admin.preview_title"),
            parts[page],
            ViewState(
                route=PREVIEW, params=PreviewParams(text_page=page).model_dump(), actions=actions
            ),
            tuple(rows),
        )
