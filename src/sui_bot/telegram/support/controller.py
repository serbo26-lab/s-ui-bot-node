"""Use one owner/admin support browser with durable source and return contexts."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from aiogram.types import CallbackQuery, Message

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.directory import DirectoryViews
from sui_bot.telegram.support.forms.controller import FormController
from sui_bot.telegram.support.params import (
    ADMIN_DIRECTORY,
    ADMIN_HISTORY,
    DIRECTORY,
    HISTORY,
    DirectoryParams,
    HistoryParams,
)
from sui_bot.telegram.support.publication.publisher import HistoryPublisher

ShowMenu = Callable[[int, int | None], Awaitable[None]]
ExternalRestore = Callable[[View, int], Awaitable[None]]
DIRECTORIES = frozenset({DIRECTORY, ADMIN_DIRECTORY})
HISTORIES = frozenset({HISTORY, ADMIN_HISTORY})


class SupportController:
    def __init__(
        self,
        directories: DirectoryViews,
        histories: HistoryPublisher,
        publisher: ScreenPublisher,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
        restore_external: ExternalRestore,
        forms: FormController,
        *,
        show_menu: ShowMenu,
        open_profile: ActionHandler | None = None,
    ) -> None:
        self.directories, self.histories, self.publisher = directories, histories, publisher
        self.locks, self.allowed, self.administrator = locks, allowed, administrator
        self.restore_external = restore_external
        self.forms = forms
        self.open_profile = open_profile
        self.show_menu = show_menu

    def actor(self, view: View) -> Actor:
        if not self.allowed(view.actor_id):
            raise NavigationUnavailable()
        administrative = view.requires_admin
        if administrative and not self.administrator(view.actor_id):
            raise NavigationUnavailable()
        return Actor(view.actor_id, administrative)

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is None or not self.allowed(actor.id):
            return
        async with self.locks.hold(actor.id):
            await self.directory(Actor(actor.id), DirectoryParams(home=True))

    async def open_callback(self, query: CallbackQuery) -> None:
        actor = private_actor(query)
        if actor is not None and self.allowed(actor.id) and isinstance(query.message, Message):
            async with self.locks.hold(actor.id):
                await self.directory(
                    Actor(actor.id),
                    DirectoryParams(home=True),
                    message_id=query.message.message_id,
                )
        await query.answer()

    async def from_admin(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        if not self.administrator(action.view.actor_id):
            raise NavigationUnavailable()
        await self.directory(
            Actor(action.view.actor_id, True),
            DirectoryParams(),
            parent=action.view.token,
            message_id=message_id,
        )
        return None

    async def directory(
        self,
        actor: Actor,
        params: DirectoryParams,
        *,
        parent: str | None = None,
        message_id: int | None = None,
    ) -> View:
        return await self.publisher.show(
            actor.user_id,
            await self.directories.build(actor, params, back=parent is not None),
            now=datetime.now(UTC),
            parent_token=parent,
            message_id=message_id,
            requires_admin=actor.administrator,
            administrator=self.administrator(actor.user_id),
        )

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        self.actor(action.view)
        try:
            if action.name == "profile":
                if self.open_profile is None or not action.view.requires_admin:
                    raise NavigationUnavailable()
                return await self.open_profile(action, data, message_id)
            if action.name in {"create", "reply", "note"}:
                return await self.forms.begin(action, data, message_id)
            if action.name == "close":
                await self._close(action, data, message_id)
                if action.view.state.route == DIRECTORY and action.view.state.params.get("home"):
                    await self.show_menu(action.view.actor_id, action.source_update_id)
            elif action.name == "back":
                origin = await self.publisher.navigation.parent(
                    data,
                    action.view.actor_id,
                    action.view.actor_id,
                    message_id,
                    now=datetime.now(UTC),
                    administrator=self.administrator(action.view.actor_id),
                )
                await self.restore(origin, message_id, replacing=action.view.token)
            elif action.view.state.route in DIRECTORIES:
                return await self._browse(action, message_id)
            else:
                return await self._history(action, message_id)
        except TicketUnavailable, ValueError:
            return await self.directories.copy.text("support.unavailable")
        return None

    async def _close(self, action: ResolvedAction, data: str, message_id: int) -> None:
        known = await self.histories.repository.by_view(action.view.token)
        if known is None:
            await self.publisher.close(
                data,
                action.view.actor_id,
                message_id,
                now=datetime.now(UTC),
                administrator=self.administrator(action.view.actor_id),
            )
            return
        await self.publisher.navigation.close(
            data,
            action.view.actor_id,
            action.view.actor_id,
            message_id,
            now=datetime.now(UTC),
            administrator=self.administrator(action.view.actor_id),
        )
        await self.histories.release(action.view.token, close_message_id=message_id)

    async def _browse(self, action: ResolvedAction, message_id: int) -> str | None:
        params = DirectoryParams.model_validate(action.view.state.params)
        actor = self.actor(action.view)
        if action.name.startswith("ticket_"):
            return await self._show_history(
                actor,
                HistoryParams.model_validate(
                    {**action.params, "directory_token": action.view.token}
                ),
                message_id,
                parent=action.view.token,
                replacing=action.view.token,
            )
        selected = DirectoryParams.model_validate({**params.model_dump(), **action.params})
        parent = action.view.parent_token
        if action.name.startswith("filter_"):
            selected = selected.model_copy(update={"after": None})
            parent = action.view.token
        elif action.name == "next":
            parent = action.view.token
        elif action.name == "clear_search":
            selected = selected.model_copy(update={"query": None, "after": None})
            parent = action.view.token
        elif action.name != "refresh":
            raise NavigationUnavailable()
        await self.directory(actor, selected, parent=parent, message_id=message_id)
        return None

    async def _history(self, action: ResolvedAction, message_id: int) -> str | None:
        params = HistoryParams.model_validate(action.view.state.params)
        if action.name == "directory":
            if params.directory_token is None:
                raise NavigationUnavailable()
            origin = await self.publisher.navigation.origin(
                params.directory_token,
                action.view.actor_id,
                action.view.actor_id,
                now=datetime.now(UTC),
                administrator=self.administrator(action.view.actor_id),
            )
            await self.restore(origin, message_id, replacing=action.view.token)
            return None
        if action.name not in {"older", "latest", "refresh"}:
            raise NavigationUnavailable()
        selected = HistoryParams.model_validate({**params.model_dump(), **action.params})
        parent = action.view.parent_token
        if action.name == "older":
            selected = selected.model_copy(update={"page": params.page + 1})
            parent = action.view.token
        elif action.name == "latest":
            selected = selected.model_copy(update={"before": None, "page": 1})
            parent = params.directory_token
        return await self._show_history(
            self.actor(action.view),
            selected,
            message_id,
            parent=parent,
            replacing=action.view.token,
        )

    async def _show_history(
        self,
        actor: Actor,
        params: HistoryParams,
        message_id: int,
        *,
        parent: str | None,
        replacing: str,
    ) -> str | None:
        publication = await self.histories.show(
            actor,
            params,
            message_id,
            parent_token=parent,
            replaces_token=replacing,
        )
        if publication.phase in {"failed", "ambiguous", "abandoned"}:
            return await self.directories.copy.text("support.history.failed")
        return None

    async def restore(self, origin: View, message_id: int, *, replacing: str) -> None:
        if origin.state.route in DIRECTORIES:
            await self.directory(
                self.actor(origin),
                DirectoryParams.model_validate(origin.state.params),
                parent=origin.parent_token,
                message_id=message_id,
            )
            await self.histories.release(replacing, keep_message_id=message_id)
        elif origin.state.route in HISTORIES:
            await self._show_history(
                self.actor(origin),
                HistoryParams.model_validate(origin.state.params),
                message_id,
                parent=origin.parent_token,
                replacing=replacing,
            )
        else:
            await self.restore_external(origin, message_id)
            await self.histories.release(replacing, keep_message_id=message_id)
