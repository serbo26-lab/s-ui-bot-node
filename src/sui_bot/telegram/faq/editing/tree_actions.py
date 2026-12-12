"""Apply explicit tree mutations and restore the actual management origin."""

from datetime import UTC, datetime
from typing import Literal

from sui_bot.faq.models import FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.faq.editing.params import CONFIRM, ConfirmParams, ManageParams
from sui_bot.telegram.faq.editing.screens import AdminFaqScreens


class TreeActions:
    def __init__(self, screens: AdminFaqScreens) -> None:
        self.screens = screens

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if not self.screens.administrator(action.view.actor_id):
            raise NavigationUnavailable()
        try:
            await self._act(action, data, message_id)
        except FaqConflict:
            return await self.screens.views.label("faq.manage.conflict")
        except FaqUnavailable, FaqInvalid:
            return await self.screens.views.label("faq.manage.unavailable")
        return None

    async def _act(self, action: ResolvedAction, data: str, message_id: int) -> None:
        view, name, now = action.view, action.name, datetime.now(UTC)
        if await self.screens.navigate(action, data, message_id):
            return
        if view.state.route == CONFIRM:
            await self._commit(action, message_id)
            return
        params = ManageParams.model_validate(view.state.params)
        if name in {"delete", "clear"}:
            operation: Literal["delete", "clear"] = "delete" if name == "delete" else "clear"
            await self._confirm(action, params, operation, message_id)
            return
        if name == "visibility":
            enabled = action.params.get("enabled")
            if type(enabled) is not bool:
                raise NavigationUnavailable()
            await self.screens.tree.faq.set_enabled(
                params.entry_id, enabled, expected_revision=params.revision, now=now
            )
        elif name in {"up", "down"}:
            offset = -1 if name == "up" else 1
            await self.screens.tree.faq.shift(
                params.entry_id, offset, expected_revision=params.revision, now=now
            )
        elif name != "refresh":
            raise NavigationUnavailable()
        await self.screens.show(
            view.actor_id,
            await self.screens.tree.settings(params.entry_id),
            parent=view.parent_token,
            message_id=message_id,
        )

    async def _confirm(
        self,
        action: ResolvedAction,
        params: ManageParams,
        operation: Literal["delete", "clear"],
        message_id: int,
    ) -> None:
        view = action.view
        if view.parent_token is None:
            raise NavigationUnavailable()
        origin = await self.screens.origin(view.parent_token, view.actor_id)
        destination = origin
        if operation == "delete":
            if origin.parent_token is None:
                raise NavigationUnavailable()
            destination = await self.screens.origin(origin.parent_token, view.actor_id)
        selected = ConfirmParams(
            entry_id=params.entry_id,
            revision=params.revision,
            operation=operation,
            return_token=destination.token,
        )
        screen = await self.screens.tree.confirmation(selected)
        await self.screens.show(view.actor_id, screen, parent=view.token, message_id=message_id)

    async def _commit(self, action: ResolvedAction, message_id: int) -> None:
        if action.name != "confirm":
            raise NavigationUnavailable()
        params = ConfirmParams.model_validate(action.view.state.params)
        destination = await self.screens.origin(params.return_token, action.view.actor_id)
        if params.operation == "clear":
            await self.screens.tree.faq.clear(
                expected_revision=params.revision, now=datetime.now(UTC)
            )
        else:
            await self.screens.tree.faq.delete(params.entry_id, expected_revision=params.revision)
        await self.screens.restore(destination, message_id)
