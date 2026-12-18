"""One control card refers to the separately delivered, receipt-backed native preview."""

from dataclasses import asdict

from pydantic import JsonValue

from sui_bot.broadcasts.audiences import Audience
from sui_bot.broadcasts.models import Form
from sui_bot.broadcasts.results import BroadcastResults
from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.broadcasts.params import FORM, FormParams
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.screens import Screen, ScreenButton


class BroadcastViews:
    def __init__(
        self, copy: SqlCopy, deliveries: DeliveryRepository, results: BroadcastResults
    ) -> None:
        self.copy, self.deliveries, self.results = copy, deliveries, results

    async def build(self, form: Form, *, observation_failed: bool = False) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase == "body":
            body = await self.copy.content.get("broadcast.body.prompt")
        elif form.phase == "buttons":
            body = await self.copy.content.get("broadcast.buttons.prompt")
        elif form.phase == "saved":
            result = await self.results.read(form.id)
            body = await self.copy.fill(
                "broadcast.result", **{key: str(value) for key, value in asdict(result).items()}
            )
        else:
            body = await self._preview(form, actions, rows, observation_failed)
        if form.phase in {"body", "buttons"} and form.body is not None:
            actions["review"] = {}
            rows.append((await controls.button(self.copy, "broadcast.review", "review"),))
        rows.append((await controls.button(self.copy, "broadcast.refresh", "refresh"),))
        await controls.tail(
            self.copy,
            rows,
            back=True,
            back_key="button.back" if form.phase == "saved" else "broadcast.cancel",
        )
        return Screen(
            await self.copy.content.get("broadcast.title"),
            body,
            ViewState(
                route=FORM,
                params=FormParams(form_id=form.id, revision=form.revision).model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )

    async def _preview(
        self,
        form: Form,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
        failed: bool,
    ) -> RichText:
        for selected in Audience:
            action = "audience_" + selected.value
            actions[action] = {"audience": selected.value}
            label = await self.copy.fill(
                "broadcast.audience.option",
                selected=await self.copy.text(
                    "broadcast.selected" if selected == form.audience else "broadcast.unselected"
                ),
                name=await self.copy.text("broadcast.audience." + selected.value),
            )
            rows.append((ScreenButton(label.text, action),))
        for action in ("body", "buttons", "clear_buttons"):
            actions[action] = {}
            rows.append((await controls.button(self.copy, "broadcast." + action, action),))
        if failed or form.selection is None or form.preview_job is None:
            return await self.copy.content.get("broadcast.observation_unavailable")
        preview = await self.deliveries.get(form.preview_job)
        if preview.phase == "done":
            actions["confirm"] = {}
            rows.insert(0, (await controls.button(self.copy, "broadcast.confirm", "confirm"),))
        return await self.copy.fill(
            "broadcast.preview",
            audience=await self.copy.text("broadcast.audience." + form.audience.value),
            count=str(len(form.selection.recipients)),
            warning=str(form.selection.unreachable_warning),
            excluded=str(form.selection.excluded_unreachable),
            administrators=str(form.selection.excluded_administrators),
            buttons=str(len(form.buttons)),
            preview=await self.copy.text("broadcast.preview." + preview.phase),
        )
