"""Show input prompts and formatted, unpublished previews from the same draft."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.content.splitting import split
from sui_bot.faq.editing.models import DraftUnavailable, EditDraft, EditField, EditKind, EditPhase
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.content import document_text
from sui_bot.telegram.faq.editing.params import DRAFT, DraftParams
from sui_bot.telegram.screens import Screen, ScreenButton


class DraftViews:
    def __init__(self, content: ContentRepository) -> None:
        self.content = content

    async def button(self, key: str, action: str) -> ScreenButton:
        return ScreenButton((await self.content.get(key)).text, action)

    async def build(self, draft: EditDraft, params: DraftParams) -> Screen:
        if draft.revision != params.revision or draft.phase not in {
            EditPhase.INPUT,
            EditPhase.PREVIEW,
        }:
            raise DraftUnavailable()
        actions: dict[str, dict[str, JsonValue]] = {}
        rows: list[tuple[ScreenButton, ...]] = []
        if draft.phase == EditPhase.INPUT:
            title = await self.content.get("faq.edit.input_title")
            body = await self.content.get("faq.edit.prompt_" + str(draft.input_field))
            current = params
        else:
            title, body, current = await self._preview(draft, params, actions, rows)
        if (
            draft.kind != EditKind.CREATE_LINK
            and draft.url is None
            and (draft.phase == EditPhase.PREVIEW or draft.input_field == EditField.BODY)
        ):
            actions["empty"] = {}
            rows.append((await self.button("faq.edit.empty", "empty"),))
        rows.append((await self.button("faq.edit.cancel", "back"),))
        rows.append((await self.button("button.close", "close"),))
        return Screen(
            title,
            body,
            ViewState(route=DRAFT, params=current.model_dump(), actions=actions),
            tuple(rows),
        )

    async def _preview(
        self,
        draft: EditDraft,
        params: DraftParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> tuple[RichText, RichText, DraftParams]:
        heading = RichText(draft.title or (await self.content.get("faq.browser_title")).text)
        body = draft.body
        if draft.kind == EditKind.CREATE_LINK or draft.url is not None:
            body = RichText(draft.url or (await self.content.get("faq.edit.url_missing")).text)
        chunks = split(document_text(heading, body), max_units=3600)
        text_page = min(params.text_page, len(chunks) - 1)
        fields = (
            [EditField.BODY] if draft.kind == EditKind.ROOT else [EditField.TITLE, EditField.BODY]
        )
        if draft.kind == EditKind.CREATE_LINK or draft.url is not None:
            fields = [EditField.TITLE, EditField.URL]
        for selected in fields:
            actions[str(selected)] = {}
            rows.append((await self.button("faq.edit." + selected, selected),))
        complete_title = draft.kind == EditKind.ROOT or bool(draft.title.strip())
        complete_url = draft.kind != EditKind.CREATE_LINK or draft.url is not None
        if complete_title and complete_url:
            actions["save"] = {}
            rows.append((await self.button("faq.edit.save", "save"),))
        for name, target in (("previous", text_page - 1), ("next", text_page + 1)):
            if 0 <= target < len(chunks):
                actions[name] = {"text_page": target}
                rows.append((await self.button("faq.text_" + name, name),))
        current = params.model_copy(update={"text_page": text_page})
        return await self.content.get("faq.edit.preview_title"), chunks[text_page], current
