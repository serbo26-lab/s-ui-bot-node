"""Input and staged previews reuse catalog copy, rich paging and navigation controls."""

from pydantic import JsonValue

from sui_bot.catalog.editing.models import EditField, EditForm, EditPhase, EditUnavailable
from sui_bot.content.splitting import split
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.catalog.params import FORM, FormParams
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.screens import Screen, ScreenButton


class FormViews:
    def __init__(self, views: CatalogViews) -> None:
        self.views, self.copy = views, views.copy

    async def build(self, form: EditForm, params: FormParams) -> Screen:
        if form.revision != params.revision or form.phase not in {
            EditPhase.INPUT,
            EditPhase.PREVIEW,
        }:
            raise EditUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        selected = form.selected.value
        current = params
        if form.phase == EditPhase.INPUT:
            title = await self.copy.content.get("catalog.form.input_title")
            body = await self.copy.fill("catalog.form.prompt." + selected, current=form.value)
        else:
            title = await self.copy.content.get("catalog.form.preview_title")
            parts = split(form.value, 3000) or (
                await self.copy.content.get("catalog.description.empty"),
            )
            page = min(params.text_page, len(parts) - 1)
            current = params.model_copy(update={"text_page": page})
            body = await self.copy.fill(
                "catalog.form.preview",
                field=await self.copy.text("catalog.field." + selected),
                value=parts[page],
                page=str(page + 1),
                pages=str(len(parts)),
            )
            actions.update({"edit_again": {}, "save": {}})
            rows.append((await self.views.button("catalog.form.edit_again", "edit_again"),))
            rows.append(
                (
                    await self.views.button(
                        "catalog.form.create"
                        if form.selected == EditField.NEW
                        else "catalog.form.save",
                        "save",
                    ),
                )
            )
            await self.views.text_pages(page, len(parts), actions, rows)
        if form.selected == EditField.DESCRIPTION:
            actions["empty"] = {}
            rows.append((await self.views.button("catalog.form.empty", "empty"),))
        await self.views.tail(rows, back=True, back_key="catalog.form.cancel")
        return Screen(
            title,
            body,
            ViewState(route=FORM, params=current.model_dump(), actions=actions),
            tuple(rows),
        )
