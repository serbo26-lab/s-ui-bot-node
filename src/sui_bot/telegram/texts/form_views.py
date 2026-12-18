"""A text input prompt and native template/result review share one persisted form."""

from pydantic import JsonValue

from sui_bot.content.editing.models import TextForm
from sui_bot.content.editing.store import template
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.texts.params import FORM, TextFormParams
from sui_bot.telegram.texts.views import TextViews


class TextFormViews:
    def __init__(self, views: TextViews) -> None:
        self.views, self.copy = views, views.copy

    async def build(self, form: TextForm, params: TextFormParams) -> Screen:
        selected = template(form.content_key)
        actions: dict[str, dict[str, JsonValue]] = {"empty": {}} if selected.allow_empty else {}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase == "input":
            title = await self.copy.content.get(
                self.views.slot_key("texts.input.title", form.content_key)
            )
            body = await self.copy.content.get(selected.input_prompt)
            actions["review"] = {}
            rows.append((await controls.button(self.copy, "texts.review", "review"),))
        else:
            title = await self.copy.content.get("texts.preview.title")
            body, page, count, raw = await self.views.body(
                self.views.slot_key("texts.preview.body", form.content_key),
                form.value,
                params.text_page,
                params.raw,
                slot=form.content_key,
            )
            params = params.model_copy(update={"text_page": page, "raw": raw})
            actions.update({"save": {}, "edit_again": {}})
            rows.append(
                (
                    await controls.button(
                        self.copy, self.views.slot_key("texts.save", form.content_key), "save"
                    ),
                )
            )
            rows.append((await controls.button(self.copy, "texts.edit_again", "edit_again"),))
            await self.views.view_controls(page, count, raw, actions, rows)
        if selected.allow_empty:
            rows.append(
                (
                    await controls.button(
                        self.copy,
                        self.views.slot_key("texts.empty_action", form.content_key),
                        "empty",
                    ),
                )
            )
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            title,
            body,
            ViewState(
                route=FORM,
                params=params.model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
