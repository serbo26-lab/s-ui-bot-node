"""Resolve the actual ticket owner before entering the shared administrator profile."""

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.support.models import Actor
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import ProfileParams
from sui_bot.telegram.support.params import ADMIN_HISTORY, HistoryParams


class SupportProfileEntry:
    def __init__(self, support: SupportRepository, profiles: ProfileController) -> None:
        self.support, self.profiles = support, profiles

    async def open(self, action: ResolvedAction, _data: str, message_id: int) -> str | None:
        self.profiles.require(action.view.actor_id)
        if action.view.state.route != ADMIN_HISTORY or not action.view.requires_admin:
            raise NavigationUnavailable()
        params = HistoryParams.model_validate(action.view.state.params)
        ticket = await self.support.get(Actor(action.view.actor_id, True), params.ticket_id)
        await self.profiles.show(
            action.view.actor_id,
            ProfileParams(telegram_id=ticket.user_id),
            parent=action.view.token,
            message_id=message_id,
        )
        return None
