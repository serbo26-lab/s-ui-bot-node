"""Only an explicit current issuance action can reach the native write adapter."""

from collections.abc import Callable
from datetime import UTC, datetime

from aiogram.types import CallbackQuery, Message

from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.features.models import FeatureUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import Screen, ScreenPublisher
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.params import SubscriptionParams
from sui_bot.telegram.trials.views import TRIAL, TrialParams, TrialViews
from sui_bot.trials.issuance import TrialIssuance, TrialMenuPage
from sui_bot.trials.models import Phase, TrialUnavailable

ERRORS = (TrialUnavailable, PanelError, GroupUnavailable, CatalogUnavailable, FeatureUnavailable)


class TrialController:
    def __init__(
        self,
        views: TrialViews,
        service: TrialIssuance | None,
        publisher: ScreenPublisher,
        subscriptions: SubscriptionController,
        locks: ActorLocks,
        allowed: Callable[[int], bool],
    ) -> None:
        self.views, self.service, self.publisher = views, service, publisher
        self.subscriptions, self.locks, self.allowed = subscriptions, locks, allowed

    async def available(self, telegram_id: int, page: TrialMenuPage | None = None) -> bool:
        return self.service is not None and await self.service.available(telegram_id, page)

    async def show(
        self, telegram_id: int, message_id: int | None = None, *, text_page: int = 0
    ) -> None:
        if not self.allowed(telegram_id):
            raise NavigationUnavailable()
        try:
            screen = await self.current_screen(telegram_id, message_id, text_page)
        except ERRORS:
            screen = await self.views.unavailable()
        if screen is None:
            return
        await self.publisher.show(telegram_id, screen, now=datetime.now(UTC), message_id=message_id)

    async def current_screen(
        self, telegram_id: int, message_id: int | None, text_page: int = 0
    ) -> Screen | None:
        if self.service is None:
            return await self.views.unavailable()
        try:
            return await self.views.preview(self.service, telegram_id, text_page)
        except TrialUnavailable:
            grant = await self.service.existing(telegram_id)
            if grant is None:
                return await self.views.unavailable()
            if grant.phase != Phase.ISSUED:
                return await self.views.pending(grant)
            await self.subscriptions.show(
                telegram_id, SubscriptionParams(client_id=grant.client_id), message_id
            )
            return None

    async def open_message(self, message: Message) -> None:
        actor = private_actor(message)
        if actor is not None and self.allowed(actor.id):
            async with self.locks.hold(actor.id):
                await self.show(actor.id)

    async def open_callback(self, query: CallbackQuery) -> None:
        actor = private_actor(query)
        if actor is not None and self.allowed(actor.id) and isinstance(query.message, Message):
            async with self.locks.hold(actor.id):
                await self.show(actor.id, query.message.message_id)
        await query.answer()

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        view = action.view
        if view.requires_admin or view.state.route != TRIAL or not self.allowed(view.actor_id):
            raise NavigationUnavailable()
        if action.name == "close":
            await self.publisher.close(
                data, view.actor_id, message_id, now=datetime.now(UTC), administrator=False
            )
            return None
        if action.name not in {"issue", "reconcile", "refresh", "text_previous", "text_next"}:
            raise NavigationUnavailable()
        params = TrialParams.model_validate({**view.state.params, **action.params})
        if self.service is not None:
            try:
                if action.name == "issue":
                    await self.service.issue(view.actor_id)
                elif action.name == "reconcile":
                    await self.service.reconcile(view.actor_id)
            except ERRORS:
                pass
        await self.show(view.actor_id, message_id, text_page=params.text_page)
        return None
