"""Administrative trial controls describe actual policy and never issue access."""

from pydantic import JsonValue

from sui_bot.features.models import PolicyRevision
from sui_bot.identifiers import Positive
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import InputFormParams, Params
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.trials.settings import SettingField
from sui_bot.trials.settings_editing import TrialSettingsEdits
from sui_bot.trials.settings_store import SettingsForm

SETTINGS = "admin.trial.settings"
FORM = "admin.trial.settings.form"


class SettingsParams(Params):
    revision: Positive
    policy: PolicyRevision


async def setting_value(copy: SqlCopy, selected: SettingField, value: int) -> str:
    if selected.toggle:
        return await copy.text("information.enabled" if value else "information.disabled")
    return (await copy.fill("trial.admin.days", days=str(value))).text


class TrialSettingsViews:
    def __init__(self, copy: SqlCopy, edits: TrialSettingsEdits) -> None:
        self.copy, self.edits = copy, edits

    async def frame(self, *, back: bool) -> Screen:
        current = await self.edits.current()
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}, "description": {}, "preview": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        actions["locals"] = {}
        actions["warp"] = {}
        rows.append((await controls.button(self.copy, "local.title", "locals"),))
        rows.append((await controls.button(self.copy, "warp.title", "warp"),))
        actions["remark"] = {}
        rows.append((await controls.button(self.copy, "remark.title", "remark"),))
        labels: dict[str, str] = {}
        for selected in SettingField:
            name = selected.value
            labels[name] = await setting_value(self.copy, selected, current.value(selected))
            actions[name] = {}
            rows.append((await controls.button(self.copy, "trial.admin.edit." + name, name),))
        rows.extend(
            [
                (await controls.button(self.copy, "trial.admin.description", "description"),),
                (await controls.button(self.copy, "trial.admin.preview_title", "preview"),),
                (await controls.button(self.copy, "trial.refresh", "refresh"),),
            ]
        )
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("trial.admin.title"),
            await self.copy.fill("trial.admin.body", **labels),
            ViewState(
                route=SETTINGS,
                params=SettingsParams(
                    revision=current.settings.revision, policy=current.policy.revision
                ).model_dump(mode="json"),
                actions=actions,
            ),
            tuple(rows),
        )

    async def form(self, form: SettingsForm) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        name = await self.copy.content.get("trial.admin.field." + form.selected.value)
        if form.phase == "input":
            body = await self.copy.fill(
                "trial.admin.prompt",
                field=name,
                current=await setting_value(self.copy, form.selected, form.previous_value),
                explanation=await self.copy.content.get("trial.admin.help." + form.selected.value),
            )
        else:
            body = await self.copy.fill(
                "trial.admin.confirm",
                field=name,
                before=await setting_value(self.copy, form.selected, form.previous_value),
                after=await setting_value(self.copy, form.selected, form.value or 0),
                explanation=await self.copy.content.get("trial.admin.help." + form.selected.value),
            )
            actions["save"] = {}
            rows.append((await controls.button(self.copy, "trial.admin.save", "save"),))
            if not form.selected.toggle:
                actions["edit"] = {}
                rows.append((await controls.button(self.copy, "texts.edit_again", "edit"),))
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get("trial.admin.title"),
            body,
            ViewState(
                route=FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
