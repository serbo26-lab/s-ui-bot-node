"""Build a current FAQ screen without embedding article text in handlers."""

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.content.splitting import split
from sui_bot.faq.models import Entry
from sui_bot.faq.repository import FaqRepository
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.content import document_text
from sui_bot.telegram.screens import Screen, ScreenButton

FAQ_VIEW = "faq.browse"


class BrowseParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    entry_id: int = Field(default=0, strict=True, ge=0)
    children_page: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    text_page: int = Field(default=0, strict=True, ge=0, le=1_000_000)
    home_parent: str | None = Field(default=None, repr=False)


class FaqViews:
    def __init__(self, faq: FaqRepository, content: ContentRepository) -> None:
        self.faq, self.content = faq, content

    async def label(self, key: str) -> str:
        return (await self.content.get(key)).text

    async def build(self, params: BrowseParams, *, back: bool) -> Screen:
        page = await self.faq.page(params.entry_id, page=params.children_page)
        if params.children_page and not page.children:
            last = max(0, (page.total_children - 1) // 10)
            page = await self.faq.page(params.entry_id, page=last)
        title = RichText(page.entry.title or await self.label("faq.browser_title"))
        body = page.entry.body
        if not body.text and not page.total_children:
            body = await self.content.get("faq.empty")
        chunks = split(document_text(title, body))
        text_page = min(params.text_page, len(chunks) - 1)
        if len(chunks) > 1:
            title, body = RichText(""), chunks[text_page]
        current = params.model_copy(
            update={"children_page": page.page_index, "text_page": text_page}
        )
        actions: dict[str, dict[str, JsonValue]] = {}
        rows = self._children(page.children, actions)
        for kind, index, last in (
            ("text", text_page, len(chunks) - 1),
            ("children", page.page_index, (page.total_children - 1) // 10),
        ):
            controls = await self._pagination(kind, index, last, actions)
            if controls:
                rows.append(controls)
        if back:
            rows.append((ScreenButton(await self.label("button.back"), "back"),))
        if params.entry_id:
            actions["faq_root"] = {}
            rows.append((ScreenButton(await self.label("faq.root_button"), "faq_root"),))
        rows.append((ScreenButton(await self.label("button.close"), "close"),))
        return Screen(
            title,
            body,
            ViewState(route=FAQ_VIEW, params=current.model_dump(), actions=actions),
            tuple(rows),
        )

    @staticmethod
    def _children(
        entries: tuple[Entry, ...], actions: dict[str, dict[str, JsonValue]]
    ) -> list[tuple[ScreenButton, ...]]:
        rows: list[tuple[ScreenButton, ...]] = []
        for entry in entries:
            action = "open_" + str(entry.id)
            if entry.url is not None:
                rows.append((ScreenButton(entry.title, url=entry.url),))
            else:
                actions[action] = {"entry_id": entry.id}
                rows.append((ScreenButton(entry.title, action=action),))
        return rows

    async def _pagination(
        self, kind: str, index: int, last: int, actions: dict[str, dict[str, JsonValue]]
    ) -> tuple[ScreenButton, ...]:
        controls = []
        for direction, offset in (("previous", -1), ("next", 1)):
            target = index + offset
            if 0 <= target <= last:
                action = kind + "_" + direction
                actions[action] = {kind + "_page": target}
                controls.append(ScreenButton(await self.label("faq." + action), action))
        return tuple(controls)
