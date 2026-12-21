"""SQL text explains actual trial state; opening a preview never reserves access."""

from pydantic import Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.traffic import with_sizes
from sui_bot.trials.basis import Basis
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.models import Grant, Phase, TrialSettings

TRIAL = "customer.trial"


class TrialParams(Params):
    text_page: int = Field(default=0, strict=True, ge=0)


class TrialViews:
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def preview(self, service: TrialIssuance, telegram_id: int, text_page: int = 0) -> Screen:
        config, selected = await service.preview(telegram_id)
        return await self.screen(
            await self.preview_body(config, selected),
            {"issue": {}},
            "trial.issue",
            "issue",
            text_page=text_page,
        )

    async def preview_body(self, config: TrialSettings, selected: Basis) -> RichText:
        quota = selected.period.terms.quota_bytes
        traffic = (
            await self.copy.content.get("trial.unlimited")
            if quota is None
            else await with_sizes(self.copy, "trial.quota", {"value": quota})
        )
        return await self.copy.fill(
            "trial.preview",
            days=str(config.duration_days),
            offer=selected.offer.metadata.title,
            traffic=traffic,
            description=await self.copy.content.get("trial.description"),
        )

    async def pending(self, grant: Grant) -> Screen:
        reserved = grant.phase == Phase.RESERVED
        return await self.screen(
            await self.copy.content.get("trial.reserved" if reserved else "trial.pending"),
            {"issue" if reserved else "reconcile": {}},
            "trial.issue" if reserved else "trial.reconcile",
            "issue" if reserved else "reconcile",
        )

    async def unavailable(self) -> Screen:
        return await self.screen(await self.copy.content.get("trial.unavailable"), {})

    async def screen(
        self,
        body: RichText,
        actions: dict[str, dict[str, JsonValue]],
        key: str | None = None,
        action: str | None = None,
        *,
        text_page: int = 0,
    ) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = []
        if key is not None and action is not None:
            rows.append((await controls.button(self.copy, key, action),))
        parts = split(body, 2800) or (RichText(""),)
        page = min(text_page, len(parts) - 1)
        await controls.text_pages(self.copy, page, len(parts), actions, rows, prefix="catalog")
        if action is None:
            actions["refresh"] = {}
            rows.append((await controls.button(self.copy, "trial.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            await self.copy.content.get("trial.title"),
            parts[page],
            ViewState(
                route=TRIAL,
                params=TrialParams(text_page=page).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
