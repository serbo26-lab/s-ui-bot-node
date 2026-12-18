"""One contextual text search uses shared authorization, input ordering and card receipts."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import aiosqlite
from aiogram.types import Message, Update

from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.navigation.sources import require_current
from sui_bot.telegram import controls
from sui_bot.telegram.admin.screens import AdminScreens
from sui_bot.telegram.form_input import InputCopy, ReviewInput, TextFormRuntime
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.incoming import message_text
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.users.params import SearchParams


class DirectorySearch(ReviewInput):
    def __init__(
        self,
        runtime: TextFormRuntime,
        *,
        directory: str,
        action_name: str = "search",
        feature: str,
        search: str,
        prefix: str,
        parse: Callable[[str], str],
        present: Callable[[View, str, int], Awaitable[None]],
        restore: Callable[[View, int], Awaitable[None]],
    ) -> None:
        super().__init__(
            runtime,
            InputCopy(
                prefix + ".search.invalid", prefix + ".search.invalid", prefix + ".search.expired"
            ),
            (),
        )
        self.action_name = action_name
        self.screens = AdminScreens(runtime.publisher, runtime.administrator)
        self.directory, self.feature, self.search, self.prefix = directory, feature, search, prefix
        self.parse, self.present, self.restore = parse, present, restore

    async def begin(self, action: ResolvedAction) -> None:
        self.screens.require(action.view)
        if (
            action.view.state.route != self.directory
            or action.name != self.action_name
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
            action.view.actor_id, self.feature, update_id(action), target, now=now
        )
        rows: list[tuple[ScreenButton, ...]] = []
        await controls.tail(
            self.runtime.copy, rows, back=True, back_key=self.prefix + ".search.cancel"
        )
        await self.screens.show(
            action.view.actor_id,
            Screen(
                await self.runtime.copy.content.get(self.prefix + ".search.title"),
                await self.runtime.copy.content.get(self.prefix + ".search.prompt"),
                ViewState(
                    route=self.search,
                    params=SearchParams(input_id=context.id).model_dump(),
                    actions={},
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
        if current.state.route != self.search:
            raise NavigationUnavailable()
        selected = SearchParams.model_validate(current.state.params)
        if selected.input_id != context.id:
            raise NavigationUnavailable()
        try:
            query = self.parse(message_text(message).text)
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
            await self.present(origin, result, message_id)

    async def cancel(self, action: ResolvedAction, data: str, message_id: int) -> None:
        self.screens.require(action.view)
        if action.view.state.route != self.search:
            raise NavigationUnavailable()
        params = SearchParams.model_validate(action.view.state.params)

        async def finish() -> None:
            current = await self.runtime.inputs.current(action.view.actor_id, now=datetime.now(UTC))
            if current is None or current.feature != self.feature or current.id != params.input_id:
                raise InputUnavailable()
            await self.runtime.inputs.finish(current, update_id(action), now=datetime.now(UTC))

        await leave_form(
            self.runtime.publisher,
            action,
            data,
            message_id,
            finish,
            self.restore,
            (InputUnavailable,),
        )
