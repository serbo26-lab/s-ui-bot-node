"""Shared save/edit/cancel navigation for administrative one-decision forms."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Protocol

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.telegram.form_navigation import administrative_origin, leave_form, update_id
from sui_bot.telegram.form_params import InputFormParams
from sui_bot.telegram.screens import ScreenPublisher


class BoundForm(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def origin_token(self) -> str: ...


class ConfirmedEdits[F: BoundForm](Protocol):
    async def get(self, identifier: str, actor: int, /, *, now: datetime) -> F: ...

    async def save(
        self, identifier: str, actor: int, revision: int, update_id: int, /, *, now: datetime
    ) -> str: ...

    async def input_again(
        self, identifier: str, actor: int, revision: int, update_id: int, /, *, now: datetime
    ) -> F: ...

    async def cancel(
        self, identifier: str, actor: int, revision: int, update_id: int, /, *, now: datetime
    ) -> None: ...


class ConfirmedFormActions[F: BoundForm]:
    def __init__(
        self,
        publisher: ScreenPublisher,
        edits: ConfirmedEdits[F],
        administrator: Callable[[int], bool],
        restore: Callable[[View, int], Awaitable[None]],
        show: Callable[[F], Awaitable[None]],
        errors: tuple[type[Exception], ...],
        *,
        saved: Callable[[F, str, int], Awaitable[None]] | None = None,
    ) -> None:
        self.publisher, self.edits, self.administrator = publisher, edits, administrator
        self.restore, self.show, self.errors = restore, show, errors
        self.saved = saved

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        params = InputFormParams.model_validate(action.view.state.params)
        actor, now = action.view.actor_id, datetime.now(UTC)
        if action.name in {"back", "close"}:

            async def cancel() -> None:
                await self.edits.cancel(
                    params.form_id, actor, params.revision, update_id(action), now=now
                )

            await leave_form(
                self.publisher, action, data, message_id, cancel, self.restore, self.errors
            )
        elif action.name == "save":
            form = await self.edits.get(params.form_id, actor, now=now)
            result = await self.edits.save(
                form.id, actor, params.revision, update_id(action), now=now
            )
            if self.saved is not None:
                await self.saved(form, result, message_id)
                return
            origin, _ = await administrative_origin(
                self.publisher, actor, form.origin_token, self.administrator
            )
            await self.restore(origin, message_id)
        elif action.name == "edit":
            await self.show(
                await self.edits.input_again(
                    params.form_id, actor, params.revision, update_id(action), now=now
                )
            )
        else:
            raise NavigationUnavailable()
