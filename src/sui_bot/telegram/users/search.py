"""One contextual text search uses shared authorization, input ordering and card receipts."""

from datetime import UTC, datetime, timedelta

import aiosqlite
from aiogram.types import Message, Update

from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, ViewState
from sui_bot.navigation.sources import require_current
from sui_bot.telegram import controls
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.incoming import message_text
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.users.controller import UserController
from sui_bot.telegram.users.params import (
    DIRECTORY,
    FEATURE,
    PREFIX,
    SEARCH,
    DirectoryParams,
    SearchParams,
)
from sui_bot.users.directory import Mode
from sui_bot.users.repository import search_query


class UserSearch(ReviewInput):
    def __init__(self, browser: UserController, runtime: TextFormRuntime) -> None:
        super().__init__(
            runtime,
            InputCopy(
                PREFIX + ".search.invalid", PREFIX + ".search.invalid", PREFIX + ".search.expired"
            ),
            (),
        )
        self.browser = browser

    async def begin(self, action: ResolvedAction) -> None:
        self.browser.require(action.view)
        if (
            action.view.state.route != DIRECTORY
            or action.name != "search"
            or action.view.message_id is None
        ):
            raise NavigationUnavailable()
        now = datetime.now(UTC)

        async def target(connection: aiosqlite.Connection) -> Target[None]:
            await require_current(connection, action.view, now=now)
            return Target(
                action.view.token,
                True,
                min(action.view.expires_at, now + timedelta(minutes=15)),
                None,
            )

        context, _ = await self.runtime.inputs.begin(
            action.view.actor_id, FEATURE, update_id(action), target, now=now
        )
        rows: list[tuple[ScreenButton, ...]] = []
        await controls.tail(self.runtime.copy, rows, back=True, back_key=PREFIX + ".search.cancel")
        await self.browser.show(
            action.view.actor_id,
            Screen(
                await self.runtime.copy.content.get(PREFIX + ".search.title"),
                await self.runtime.copy.content.get(PREFIX + ".search.prompt"),
                ViewState(
                    route=SEARCH, params=SearchParams(input_id=context.id).model_dump(), actions={}
                ),
                tuple(rows),
            ),
            parent=action.view.token,
            message_id=action.view.message_id,
        )

    async def _capture(self, message: Message, context: InputContext, update: Update) -> None:
        origin, message_id = await administrative_origin(
            self.runtime.publisher, context.actor_id, context.reference, self.runtime.administrator
        )
        current = await self.runtime.publisher.navigation.current(
            context.actor_id, message_id, now=datetime.now(UTC), administrator=True
        )
        if current.state.route != SEARCH:
            raise NavigationUnavailable()
        selected = SearchParams.model_validate(current.state.params)
        if selected.input_id != context.id:
            raise NavigationUnavailable()
        try:
            query = search_query(message_text(message).text)
        except ValueError:
            query = None
        now = datetime.now(UTC)

        async def accept(
            connection: aiosqlite.Connection, _own: InputContext
        ) -> Change[str | None]:
            await require_current(connection, current, now=now)
            return Change(query, True if query is None else None)

        result = await self.runtime.inputs.change(
            context, update.update_id, accept, now=now, require_input=True
        )
        if result is None:
            await self._notice(context.actor_id, self.keys.invalid)
        else:
            await self.browser.directory(
                origin, DirectoryParams(mode=Mode.ALL, query=result), message_id
            )

    async def cancel(self, action: ResolvedAction, data: str, message_id: int) -> None:
        self.browser.require(action.view)
        if action.view.state.route != SEARCH:
            raise NavigationUnavailable()
        params = SearchParams.model_validate(action.view.state.params)

        async def finish() -> None:
            current = await self.runtime.inputs.current(action.view.actor_id, now=datetime.now(UTC))
            if current is None or current.feature != FEATURE or current.id != params.input_id:
                raise InputUnavailable()
            await self.runtime.inputs.finish(current, update_id(action), now=datetime.now(UTC))

        await leave_form(
            self.runtime.publisher,
            action,
            data,
            message_id,
            finish,
            self.browser.restore,
            (InputUnavailable,),
        )
