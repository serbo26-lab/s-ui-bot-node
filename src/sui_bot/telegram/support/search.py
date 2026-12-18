"""Support search owns a short-lived context in the existing input coordinator."""

from datetime import UTC, datetime, timedelta

import aiosqlite
from aiogram.types import Message, Update
from pydantic import BaseModel, ConfigDict, Field

from sui_bot.interaction.models import Change, InputContext, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View, ViewState
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.content import send_text
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.support.params import DirectoryParams

FEATURE = "support.search"
SEARCH = "support.search"
ADMIN_SEARCH = "admin.support.search"


async def require_source(connection: aiosqlite.Connection, origin: View) -> None:
    async with connection.execute(
        "SELECT 1 FROM navigation_messages WHERE active_token=? AND actor_id=? AND message_id=?",
        (origin.token, origin.actor_id, origin.message_id),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NavigationUnavailable()


class SearchParams(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    input_id: str = Field(pattern=r"^[0-9a-f]{32}$", repr=False)


class SearchController:
    def __init__(self, browser: SupportController, inputs: InputCoordinator) -> None:
        self.browser, self.inputs = browser, inputs
        self.copy = browser.directories.copy

    @staticmethod
    def _prompt(administrator: bool, owner_id: int | None) -> str:
        if not administrator:
            return "support.search.prompt.owner"
        return "support.search.prompt.profile" if owner_id is not None else "support.search.prompt"

    async def begin(self, action: ResolvedAction, _data: str, _message_id: int) -> str | None:
        actor = self.browser.actor(action.view)
        if action.source_update_id is None:
            raise NavigationUnavailable()

        async def target(connection: aiosqlite.Connection) -> Target[None]:
            await require_source(connection, action.view)
            return Target(action.view.token, True, datetime.now(UTC) + timedelta(minutes=15), None)

        context, _ = await self.inputs.begin(
            actor.user_id, FEATURE, action.source_update_id, target, now=datetime.now(UTC)
        )
        params = DirectoryParams.model_validate(action.view.state.params)
        screen = Screen(
            await self.copy.content.get("support.search.title"),
            await self.copy.content.get(self._prompt(actor.administrator, params.owner_id)),
            ViewState(
                route=ADMIN_SEARCH if actor.administrator else SEARCH,
                params=SearchParams(input_id=context.id).model_dump(mode="json"),
                actions={},
            ),
            ((ScreenButton(await self.copy.text("support.input.cancel"), "close"),),),
        )
        await self.browser.publisher.show(
            actor.user_id,
            screen,
            now=datetime.now(UTC),
            parent_token=action.view.token,
            requires_admin=actor.administrator,
            administrator=self.browser.administrator(actor.user_id),
        )
        return None

    async def cancel(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        actor = self.browser.actor(action.view)
        params = SearchParams.model_validate(action.view.state.params)
        current = await self.inputs.current(actor.user_id, now=datetime.now(UTC))
        if current is not None and current.id == params.input_id:
            if action.source_update_id is None:
                raise NavigationUnavailable()
            await self.inputs.finish(current, action.source_update_id, now=datetime.now(UTC))
        await self.browser.publisher.close(
            data,
            actor.user_id,
            message_id,
            now=datetime.now(UTC),
            administrator=self.browser.administrator(actor.user_id),
        )
        return None

    async def capture(
        self, message: Message, input_context: InputContext, event_update: Update
    ) -> None:
        user = private_actor(message)
        if user is None or not self.browser.allowed(user.id) or user.id != input_context.actor_id:
            return
        async with self.browser.locks.hold(user.id):
            try:
                origin = await self.browser.publisher.navigation.origin(
                    input_context.reference,
                    user.id,
                    user.id,
                    now=datetime.now(UTC),
                    administrator=self.browser.administrator(user.id),
                )
                actor = self.browser.actor(origin)
                if origin.message_id is None:
                    raise NavigationUnavailable()
                await self.browser.publisher.navigation.resolve(
                    callback_data(origin.token, "close"),
                    user.id,
                    user.id,
                    origin.message_id,
                    now=datetime.now(UTC),
                    administrator=self.browser.administrator(user.id),
                )

                async def accept(
                    connection: aiosqlite.Connection, _current: InputContext
                ) -> Change[str | None]:
                    await require_source(connection, origin)
                    query = (message.text or "").strip()
                    if not 1 <= len(query) <= 128:
                        return Change(None, True)
                    return Change(query, None)

                query = await self.inputs.change(
                    input_context,
                    event_update.update_id,
                    accept,
                    now=datetime.now(UTC),
                    require_input=True,
                )
                if query is None:
                    await send_text(
                        self.browser.publisher.bot,
                        user.id,
                        await self.copy.content.get(
                            "support.search.invalid"
                            if actor.administrator
                            else "support.search.invalid.owner"
                        ),
                    )
                    return
                previous = DirectoryParams.model_validate(origin.state.params)
                await self.browser.directory(
                    actor,
                    previous.model_copy(update={"query": query, "after": None}),
                    parent=origin.token,
                    message_id=origin.message_id,
                )
                await self.close_prompt(input_context)
            except InputUnavailable:
                return
            except NavigationUnavailable:
                await send_text(
                    self.browser.publisher.bot,
                    user.id,
                    await self.copy.content.get("support.unavailable"),
                )

    async def close_prompt(self, context: InputContext) -> None:
        async with (
            self.inputs.database.connect() as connection,
            connection.execute(
                "SELECT v.token,v.message_id FROM navigation_views v "
                "JOIN navigation_messages n ON n.active_token=v.token "
                "WHERE v.actor_id=? AND json_extract(v.state_json,'$.route') IN (?,?) "
                "AND json_extract(v.state_json,'$.params.input_id')=?",
                (context.actor_id, SEARCH, ADMIN_SEARCH, context.id),
            ) as cursor,
        ):
            prompts = list(await cursor.fetchall())
        for token, message_id in prompts:
            await self.browser.publisher.close(
                callback_data(token, "close"),
                context.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=self.browser.administrator(context.actor_id),
            )
