"""A feature-owned chooser delegates every notice to the existing SQL text editor."""

from pydantic import JsonValue

from sui_bot.navigation.models import ViewState
from sui_bot.reminders.models import Kind
from sui_bot.reminders.templates import TEMPLATES
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_params import Params
from sui_bot.telegram.screens import Screen, ScreenButton

DIRECTORY = "admin.reminders.templates"
PREFIX = "reminders.templates."


class TemplateParams(Params):
    kind: Kind | None = None


class ReminderTemplateViews:
    def __init__(self, copy: SqlCopy) -> None:
        self.copy = copy

    async def frame(self, params: TemplateParams, *, back: bool) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if params.kind is None:
            for kind in Kind:
                action = "kind_" + kind
                actions[action] = {"kind": kind.value}
                rows.append((await controls.button(self.copy, "reminders.kind." + kind, action),))
        else:
            for index, (key, selected) in enumerate(TEMPLATES.items()):
                if selected.kind != params.kind:
                    continue
                action = "template_" + str(index)
                actions[action] = {"key": key}
                label = (
                    PREFIX + "informational"
                    if selected.informational
                    else "reminders.stage." + selected.stage
                )
                rows.append((await controls.button(self.copy, label, action),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get(PREFIX + "title"),
            await self.copy.content.get(PREFIX + "body"),
            ViewState(route=DIRECTORY, params=params.model_dump(mode="json"), actions=actions),
            tuple(rows),
        )
