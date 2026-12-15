"""Compact ten-user pages keep source failures distinct from empty results."""

from datetime import UTC, datetime

from pydantic import JsonValue

from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import ViewState
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram import controls
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.users.params import DIRECTORY, PREFIX, Cursor, DirectoryParams
from sui_bot.users.directory import AccessUnavailable, Mode, UserDirectory
from sui_bot.users.models import DirectoryPage


class UserViews:
    def __init__(self, copy: SqlCopy, directory: UserDirectory) -> None:
        self.copy, self.directory = copy, directory

    async def build(self, params: DirectoryParams, *, back: bool) -> Screen:
        actions: dict[str, dict[str, JsonValue]] = {"refresh": {}, "search": {}}
        rows: list[tuple[ScreenButton, ...]] = []
        try:
            result = await self.directory.read(
                now=datetime.now(UTC),
                mode=params.mode,
                query=params.query,
                after=params.after.position() if params.after else None,
            )
        except PanelError, AccessUnavailable, CatalogChanged:
            body = await self.copy.content.get(PREFIX + ".unavailable")
        else:
            body = await self._result(result, params, actions, rows)
        filters = []
        for mode in Mode:
            action = "mode_" + mode.value
            actions[action] = {"mode": mode.value}
            label = await self.copy.content.get(PREFIX + ".mode." + mode.value)
            if mode == params.mode:
                label = await self.copy.fill(PREFIX + ".selected", label=label)
            filters.append(ScreenButton(label.text, action))
        rows.append(tuple(filters))
        rows.append(
            (
                await controls.button(self.copy, PREFIX + ".search", "search"),
                await controls.button(self.copy, PREFIX + ".refresh", "refresh"),
            )
        )
        if params.query is not None:
            actions["clear_search"] = {}
            rows.append(
                (await controls.button(self.copy, PREFIX + ".clear_search", "clear_search"),)
            )
        await controls.tail(self.copy, rows, back=back)
        return Screen(
            await self.copy.content.get(PREFIX + ".title"),
            body,
            ViewState(route=DIRECTORY, params=params.model_dump(mode="json"), actions=actions),
            tuple(rows),
        )

    async def _result(
        self,
        result: DirectoryPage,
        params: DirectoryParams,
        actions: dict[str, dict[str, JsonValue]],
        rows: list[tuple[ScreenButton, ...]],
    ) -> RichText:
        for index, user in enumerate(result.customers):
            name = "user_" + str(index)
            actions[name] = {"telegram_id": user.telegram_id}
            label = await self.copy.fill(
                PREFIX + ".row.named" if user.username else PREFIX + ".row.unnamed",
                username="@" + (user.username or ""),
                tgid=str(user.telegram_id),
            )
            rows.append((ScreenButton(label.text, name),))
        paging = []
        if params.previous is not None:
            actions["previous"] = {}
            paging.append(await controls.button(self.copy, PREFIX + ".previous", "previous"))
        if result.next_position is not None:
            position = result.next_position
            actions["next"] = {
                "after": Cursor(
                    seen=position.last_seen_at, telegram_id=position.telegram_id
                ).model_dump(mode="json")
            }
            paging.append(await controls.button(self.copy, PREFIX + ".next", "next"))
        if paging:
            rows.append(tuple(paging))
        if params.after is not None:
            actions["first"] = {}
            rows.append((await controls.button(self.copy, PREFIX + ".first", "first"),))
        query = params.query or await self.copy.text(PREFIX + ".no_search")
        note = await self.copy.content.get(
            PREFIX + ".empty" if not result.customers else PREFIX + ".hint"
        )
        if params.query is not None and result.total > 1:
            note = await self.copy.content.get(PREFIX + ".ambiguous")
        return await self.copy.fill(
            PREFIX + ".body",
            mode=await self.copy.text(PREFIX + ".mode." + params.mode.value),
            query=query,
            count=str(result.total),
            page=str(params.page),
            note=note,
        )
