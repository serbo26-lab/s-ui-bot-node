"""Compact management cards; published articles remain in the shared FAQ tree."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.repository import FaqRepository
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.faq.editing.params import HOME, MANAGE, ManageParams
from sui_bot.telegram.screens import Screen, ScreenButton


class ManagementViews:
    def __init__(self, faq: FaqRepository, content: ContentRepository) -> None:
        self.faq, self.content = faq, content

    async def label(self, key: str) -> str:
        return (await self.content.get(key)).text

    async def home(self) -> Screen:
        return Screen(
            await self.content.get("menu.admin"),
            await self.content.get("admin.intro"),
            ViewState(route=HOME, actions={"faq": {}}),
            (
                (ScreenButton(await self.label("admin.faq"), "faq"),),
                (ScreenButton(await self.label("button.close"), "close"),),
            ),
        )

    async def build(self, params: ManageParams, *, back: bool) -> Screen:
        page = await self.faq.page(
            params.entry_id, page=params.children_page, hidden=True, allow_url=True
        )
        if params.children_page and not page.children:
            page = await self.faq.page(
                params.entry_id,
                page=max(0, (page.total_children - 1) // 10),
                hidden=True,
                allow_url=True,
            )
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        for entry in page.children:
            action = "open_" + str(entry.id)
            actions[action] = {"entry_id": entry.id}
            rows.append((ScreenButton(entry.title, action),))
        for name in ("title", "body", "url", "add_page", "add_link", "refresh"):
            if name == "title" and params.entry_id == 0:
                continue
            if name == "url" and page.entry.url is None:
                continue
            if name == "body" and page.entry.url is not None:
                continue
            if name.startswith("add_") and page.entry.url is not None:
                continue
            actions[name] = {}
            rows.append((ScreenButton(await self.label("faq.edit." + name), name),))
        controls = []
        last = (page.total_children - 1) // 10
        for name, target in (("previous", page.page_index - 1), ("next", page.page_index + 1)):
            if 0 <= target <= last:
                actions[name] = {"children_page": target}
                controls.append(ScreenButton(await self.label("faq.children_" + name), name))
        if controls:
            rows.append(tuple(controls))
        if back:
            rows.append((ScreenButton(await self.label("button.back"), "back"),))
        rows.append((ScreenButton(await self.label("button.close"), "close"),))
        current = ManageParams(
            entry_id=params.entry_id, children_page=page.page_index, revision=page.revision
        )
        return Screen(
            RichText(page.entry.title or await self.label("admin.faq")),
            await self.content.get("faq.edit.manage"),
            ViewState(route=MANAGE, params=current.model_dump(), actions=actions),
            tuple(rows),
        )
