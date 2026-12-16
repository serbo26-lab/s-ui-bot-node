"""Explicit units, four stable stages and confirmation-only policy controls."""

from typing import Literal

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.identifiers import Positive
from sui_bot.navigation.models import ViewState
from sui_bot.reminders.editing import ReminderPolicyEdits
from sui_bot.reminders.fields import Field, Selection
from sui_bot.reminders.form_store import PolicyForm
from sui_bot.reminders.models import PRE_EXPIRY, Policy, Stage
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import InputFormParams, Params
from sui_bot.telegram.screens import Screen, ScreenButton

SETTINGS = "admin.reminders.settings"
STAGE = "admin.reminders.stage"
FORM = "admin.reminders.form"
PREFIX = "reminders.policy."


class PolicyParams(Params):
    revision: Positive


class StageParams(PolicyParams):
    stage: Literal[Stage.FIRST, Stage.SECOND, Stage.THIRD, Stage.FOURTH]


async def duration(copy: SqlCopy, seconds: int) -> str:
    for divisor, key in ((86400, "days"), (3600, "hours")):
        if seconds % divisor == 0:
            return (await copy.fill(PREFIX + key, count=str(seconds // divisor))).text
    return (await copy.fill(PREFIX + "seconds", count=str(seconds))).text


async def value_label(copy: SqlCopy, selection: Selection, policy: Policy) -> str:
    value = selection.value(policy)
    if selection.toggle:
        return await copy.text("information.enabled" if value else "information.disabled")
    return await duration(copy, value)


class ReminderPolicyViews:
    def __init__(self, copy: SqlCopy, edits: ReminderPolicyEdits) -> None:
        self.copy, self.edits = copy, edits

    async def frame(self, stage: Stage | None, *, back: bool) -> Screen:
        current = await self.edits.current()
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        params = PolicyParams(revision=current.revision).model_dump(mode="json")
        if stage is None:
            body = await self.copy.fill(
                PREFIX + "body",
                paid=await value_label(self.copy, Selection(Field.PAID), current.policy),
                trial=await value_label(self.copy, Selection(Field.TRIAL), current.policy),
            )
            for kind in (Field.PAID, Field.TRIAL):
                actions[kind.value] = {}
                rows.append((await controls.button(self.copy, PREFIX + kind, kind.value),))
            for index, selected in enumerate(PRE_EXPIRY):
                action = "stage_" + str(index)
                actions[action] = {"stage": selected.value}
                rows.append(
                    (await controls.button(self.copy, "reminders.stage." + selected, action),)
                )
        else:
            params = StageParams.model_validate(
                {"revision": current.revision, "stage": stage}
            ).model_dump(mode="json")
            body = await self.copy.fill(
                PREFIX + "stage",
                stage=await self.copy.content.get("reminders.stage." + stage),
                state=await value_label(self.copy, Selection(Field.ENABLED, stage), current.policy),
                interval=await duration(
                    self.copy, current.policy.intervals[PRE_EXPIRY.index(stage)]
                ),
            )
            for action in ("toggle", "days", "hours"):
                actions[action] = {}
                key = PREFIX + ("edit." + action if action in {"days", "hours"} else action)
                rows.append((await controls.button(self.copy, key, action),))
        rows.append((await controls.button(self.copy, PREFIX + "refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get(PREFIX + "title"),
            body,
            ViewState(route=STAGE if stage else SETTINGS, params=params, actions=actions),
            tuple(rows),
        )

    async def form(self, form: PolicyForm) -> Screen:
        selection = form.selection
        target = await self.copy.content.get(
            "reminders.stage." + selection.stage
            if selection.stage
            else "reminders.kind." + selection.field
        )
        labels: dict[str, str | RichText] = {
            "target": target,
            "before": await value_label(self.copy, selection, form.before),
        }
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase == "input":
            labels["unit"] = await self.copy.content.get(PREFIX + "unit." + str(selection.unit))
            body = await self.copy.fill(PREFIX + "prompt", **labels)
        else:
            if form.draft is None:
                raise ValueError("A confirmation requires a draft policy")
            labels["after"] = await value_label(self.copy, selection, form.draft)
            body = await self.copy.fill(PREFIX + "confirm", **labels)
            actions["save"] = {}
            rows.append((await controls.button(self.copy, PREFIX + "save", "save"),))
            if not selection.toggle:
                actions["edit"] = {}
                rows.append((await controls.button(self.copy, "texts.edit_again", "edit"),))
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            await self.copy.content.get(PREFIX + "title"),
            body,
            ViewState(
                route=FORM,
                params=InputFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
