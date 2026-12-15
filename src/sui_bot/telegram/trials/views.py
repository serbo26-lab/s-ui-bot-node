"""SQL text explains actual trial state; opening a preview never reserves access."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.quantities import GIB, decimal_ratio
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.models import Grant, Phase

TRIAL = "customer.trial"


class TrialViews:
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def preview(self, service: TrialIssuance, telegram_id: int) -> Screen:
        config, selected = await service.preview(telegram_id)
        quota = selected.period.terms.quota_bytes
        traffic = (
            await self.copy.content.get("trial.unlimited")
            if quota is None
            else await self.copy.fill("trial.quota", value=decimal_ratio(quota, GIB, 2))
        )
        body = await self.copy.fill(
            "trial.preview",
            days=str(config.duration_days),
            offer=selected.offer.metadata.title,
            traffic=traffic,
            description=await self.copy.content.get("trial.description"),
        )
        return await self.screen(body, {"issue": {}}, "trial.issue", "issue")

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
    ) -> Screen:
        rows: list[tuple[ScreenButton, ...]] = []
        if key is not None and action is not None:
            rows.append((await controls.button(self.copy, key, action),))
        rows.append((await controls.button(self.copy, "trial.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=False)
        return Screen(
            await self.copy.content.get("trial.title"),
            body,
            ViewState(route=TRIAL, actions={**actions, "refresh": {}}),
            tuple(rows),
        )
