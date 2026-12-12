"""Visibility, ordering and destructive-action previews from a current tree snapshot."""

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.models import EntrySettings, FaqConflict
from sui_bot.faq.repository import FaqRepository
from sui_bot.navigation.models import ViewState
from sui_bot.telegram.faq.editing.params import CONFIRM, SETTINGS, ConfirmParams, ManageParams
from sui_bot.telegram.screens import Screen, ScreenButton


class TreeViews:
    def __init__(self, faq: FaqRepository, content: ContentRepository) -> None:
        self.faq, self.content = faq, content

    async def button(self, key: str, action: str) -> ScreenButton:
        return ScreenButton((await self.content.get(key)).text, action)

    async def settings(self, entry_id: int) -> Screen:
        current = await self.faq.settings(entry_id)
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        if entry_id:
            enabled = current.entry.enabled
            actions["visibility"] = {"enabled": not enabled}
            key = "faq.manage.hide" if enabled else "faq.manage.show"
            rows.append((await self.button(key, "visibility"),))
            controls = []
            for name, possible in (
                ("up", current.can_move_up),
                ("down", current.can_move_down),
            ):
                if possible:
                    actions[name] = {}
                    controls.append(await self.button("faq.manage." + name, name))
            if controls:
                rows.append(tuple(controls))
        operation = "delete" if entry_id else "clear"
        actions[operation] = {}
        rows.extend(
            (
                (await self.button("faq.manage." + operation, operation),),
                (await self.button("faq.edit.refresh", "refresh"),),
                (await self.button("button.back", "back"),),
                (await self.button("button.close", "close"),),
            )
        )
        status = self._status(current)
        body = render(
            await self.content.get("faq.manage.summary"),
            {
                "status": (await self.content.get(status)).text,
                "count": str(current.branch_size - 1),
            },
        )
        return Screen(
            RichText(
                current.entry.title or (await self.content.get("faq.manage.root_settings")).text
            ),
            body,
            ViewState(
                route=SETTINGS,
                params=ManageParams(entry_id=entry_id, revision=current.revision).model_dump(),
                actions=actions,
            ),
            tuple(rows),
        )

    @staticmethod
    def _status(current: EntrySettings) -> str:
        if not current.entry.enabled:
            return "faq.manage.hidden"
        return "faq.manage.visible" if current.visible else "faq.manage.hidden_by_parent"

    async def confirmation(self, params: ConfirmParams) -> Screen:
        current = await self.faq.settings(params.entry_id)
        if current.revision != params.revision:
            raise FaqConflict()
        title = current.entry.title or (await self.content.get("admin.faq")).text
        body = render(
            await self.content.get("faq.manage.confirm_" + params.operation),
            {
                "title": title,
                "count": str(current.branch_size - 1),
            },
        )
        return Screen(
            await self.content.get("faq.manage.confirm_title"),
            body,
            ViewState(route=CONFIRM, params=params.model_dump(), actions={"confirm": {}}),
            (
                (
                    await self.button(
                        "faq.manage.confirm_" + params.operation + "_button", "confirm"
                    ),
                ),
                (await self.button("faq.manage.cancel", "back"),),
                (await self.button("button.close", "close"),),
            ),
        )
