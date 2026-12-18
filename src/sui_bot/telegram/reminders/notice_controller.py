"""A delivered notice opens its current owned subscription, never a forged commercial action."""

from datetime import UTC, datetime

from sui_bot.features.models import FeatureUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.monitoring.events import Observations
from sui_bot.monitoring.models import Event
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.reminders import admission
from sui_bot.reminders.outgoing import NoticeUnavailable
from sui_bot.subscriptions.catalog import CatalogChanged
from sui_bot.telegram.reminders.sending import NOTICE, ReminderDeliveries
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.params import SubscriptionParams
from sui_bot.trials.models import TrialUnavailable


class ReminderNoticeController:
    def __init__(
        self, sender: ReminderDeliveries | None, subscriptions: SubscriptionController
    ) -> None:
        self.sender, self.subscriptions = sender, subscriptions

    async def act(self, action: ResolvedAction, data: str, message: int) -> str | None:
        if self.sender is None or action.view.requires_admin or action.view.state.route != NOTICE:
            raise NavigationUnavailable()
        actor, now = action.view.actor_id, datetime.now(UTC)
        if not await self.sender.allowed(actor):
            raise NavigationUnavailable()
        if action.name == "close":
            await self.sender.publisher.close(data, actor, message, now=now, administrator=False)
            return None
        return await self.open(action, data, message)

    async def open(self, action: ResolvedAction, data: str, message: int) -> str | None:
        actor, now = action.view.actor_id, datetime.now(UTC)
        if self.sender is None or action.name not in {"subscription", "renew", "buy"}:
            raise NavigationUnavailable()
        async with (
            self.sender.database.connect() as connection,
            connection.execute(
                "SELECT * FROM reminder_generations WHERE view_token=?", (action.view.token,)
            ) as cursor,
        ):
            row = await cursor.fetchone()
        if row is None:
            raise NavigationUnavailable()
        generation = admission.generation_from(row)
        try:
            if action.name != "subscription":
                if (
                    not self.subscriptions.commerce
                    or generation.item.target.telegram_id != actor
                    or action.view.state.params.get("client_id") != generation.item.target.client_id
                    or not await self.sender.current(generation, sending=False)
                    or await self.sender.offer(generation.item) != action.name
                ):
                    raise NavigationUnavailable()
                if action.name == "buy" and action.source_update_id is not None:
                    await Observations(self.sender.database).record(
                        Event.PURCHASE_OPEN, actor, action.source_update_id, now=now
                    )
                return await self.subscriptions.commerce(action, data, message)
            source = await self.sender.queue.source.observe(now=now)
        except PanelError, CatalogChanged, TrialUnavailable, NoticeUnavailable, FeatureUnavailable:
            return await self.sender.renderer.copy.text("reminders.unavailable")
        if not any(
            target.panel_key == generation.item.target.panel_key
            and target.client_id == generation.item.target.client_id
            and target.telegram_id == actor
            for target in source.targets
        ):
            raise NavigationUnavailable()
        await self.subscriptions.show(
            actor, SubscriptionParams(client_id=generation.item.target.client_id), message
        )
        return None
