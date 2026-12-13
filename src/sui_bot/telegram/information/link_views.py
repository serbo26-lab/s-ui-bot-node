"""Bounded link management shares SQL copy, native URL rendering and existing controls."""

from pydantic import JsonValue

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.rendering import render
from sui_bot.information.editing.models import LinkForm
from sui_bot.information.models import MAX_LINKS
from sui_bot.information.repository import InformationRepository
from sui_bot.information.store import selected
from sui_bot.navigation.models import ViewState
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.information.link_params import (
    DETAIL,
    DIRECTORY,
    FORM,
    DetailParams,
    DirectoryParams,
    LinkFormParams,
)
from sui_bot.telegram.screens import Screen, ScreenButton

LINK_COPY = "information.link."


def url_text(value: str) -> RichText:
    return RichText(value, (Entity("code", 0, utf16_length(value)),))


class LinkViews:
    def __init__(self, repository: InformationRepository, copy: SqlCopy) -> None:
        self.repository, self.copy = repository, copy

    async def directory(self, params: DirectoryParams, *, back: bool) -> Screen:
        current = await self.repository.get()
        pages = max(1, (len(current.links) + 7) // 8)
        page = min(params.page, pages - 1)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        row_copy = await self.copy.content.get("information.link.row")
        statuses = {
            True: await self.copy.content.get("information.link.on"),
            False: await self.copy.content.get("information.link.off"),
        }
        for index, item in enumerate(current.links[page * 8 : (page + 1) * 8]):
            name = "link_" + str(index)
            actions[name] = {"identifier": item.id}
            label = render(
                row_copy, {"status": statuses[item.value.enabled], "label": item.value.label}
            )
            rows.append((ScreenButton(label.text, name),))
        for name, target in (("previous", page - 1), ("next", page + 1)):
            if 0 <= target < pages:
                actions[name] = {"page": target}
                rows.append((await controls.button(self.copy, LINK_COPY + name, name),))
        if len(current.links) < MAX_LINKS:
            actions["add"] = {"revision": current.revision}
            rows.append((await controls.button(self.copy, "information.link.add", "add"),))
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("information.link.directory.title"),
            await self.copy.fill(
                "information.link.directory",
                count=str(len(current.links)),
                maximum=str(MAX_LINKS),
                page=str(page + 1),
                pages=str(pages),
            ),
            ViewState(route=DIRECTORY, params={"page": page}, actions=actions),
            tuple(rows),
        )

    async def detail(self, identifier: str, *, back: bool) -> Screen:
        current = await self.repository.get()
        item = selected(current, identifier)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        for name in ("label", "url", "visibility", "remove"):
            actions[name] = {}
            rows.append((await controls.button(self.copy, LINK_COPY + name, name),))
        index = current.links.index(item)
        for name, available in (("up", index > 0), ("down", index < len(current.links) - 1)):
            if available:
                actions[name] = {}
                rows.append((await controls.button(self.copy, LINK_COPY + name, name),))
        rows.append((await controls.button(self.copy, "texts.refresh", "refresh"),))
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get("information.link.detail.title"),
            await self.copy.fill(
                "information.link.detail",
                label=item.value.label,
                url=url_text(item.value.url),
                status=await self.copy.content.get(
                    "information.enabled" if item.value.enabled else "information.disabled"
                ),
            ),
            ViewState(
                route=DETAIL,
                params=DetailParams(identifier=identifier, revision=current.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    async def form(self, form: LinkForm) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {"review": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if form.phase in {"label", "url"}:
            title = await self.copy.content.get("information.link.input.title")
            body = await self.copy.content.get("information.link.prompt." + form.phase)
            rows.append((await controls.button(self.copy, "texts.review", "review"),))
        else:
            value = form.value
            title = await self.copy.content.get("texts.preview.title")
            body = await self.copy.fill(
                "information.link.preview",
                operation=await self.copy.content.get(
                    "information.link.operation." + form.request.action
                ),
                label=value.label,
                url=url_text(value.url),
                status=await self.copy.content.get(
                    "information.enabled" if value.enabled else "information.disabled"
                ),
            )
            actions["save"] = {}
            rows.append(
                (
                    await controls.button(
                        self.copy, "information.link.save." + form.request.action, "save"
                    ),
                )
            )
            if form.request.action in {"create", "label", "url"}:
                actions["edit_again"] = {}
                rows.append((await controls.button(self.copy, "texts.edit_again", "edit_again"),))
        await controls.tail(self.copy, rows, back=True, back_key="texts.cancel")
        return Screen(
            title,
            body,
            ViewState(
                route=FORM,
                params=LinkFormParams(form_id=form.id, revision=form.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )
