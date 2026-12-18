"""Resume the sender's saved message without replaying an uncertain publication."""

from collections.abc import Callable
from datetime import datetime

from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.telegram.support.forms.controls import FormControls
from sui_bot.telegram.support.forms.intents import SenderIntent, SenderIntents
from sui_bot.telegram.support.forms.retirement import clear_before_replacement
from sui_bot.telegram.support.forms.source import FormSource
from sui_bot.telegram.support.params import ADMIN_DIRECTORY, DIRECTORY, HistoryParams
from sui_bot.telegram.support.publication.models import Publication
from sui_bot.telegram.support.publication.publisher import HistoryPublisher


class SenderPresenter:
    def __init__(
        self,
        histories: HistoryPublisher,
        allowed: Callable[[int], bool],
        administrator: Callable[[int], bool],
        clock: Callable[[], datetime],
    ) -> None:
        self.histories, self.allowed, self.administrator, self.clock = (
            histories,
            allowed,
            administrator,
            clock,
        )
        self.intents = SenderIntents(histories.repository.database)
        self.controls = FormControls(histories)

    async def show(self, intent: SenderIntent) -> Publication | None:
        async with self.histories.locks.hold(intent.actor_id):
            if not self.allowed(intent.actor_id) or (
                intent.requires_admin and not self.administrator(intent.actor_id)
            ):
                await self.intents.stop(intent.form_id, "access_revoked")
                return None
            if intent.publication_token is not None:
                row = await self.histories.resume(intent.publication_token)
            else:
                try:
                    row = await self._begin(intent)
                except NavigationUnavailable:
                    await self.intents.stop(intent.form_id, "origin_unavailable")
                    return None
                except TicketUnavailable:
                    await self.intents.stop(intent.form_id, "ticket_unavailable")
                    return None
            await self.histories.clean_artifacts(actor_id=intent.actor_id)
            return row

    async def _begin(self, intent: SenderIntent) -> Publication:
        navigation = self.histories.screens.navigation
        admin = self.administrator(intent.actor_id)
        origin = await navigation.origin(
            intent.origin_token,
            intent.actor_id,
            intent.actor_id,
            now=self.clock(),
            administrator=admin,
        )
        if origin.message_id is None:
            raise NavigationUnavailable()
        await self.controls.prompts.require_source(
            intent.form_id, origin, now=self.clock(), administrator=admin
        )
        if intent.requires_admin:
            await clear_before_replacement(
                self.histories.screens, intent.actor_id, intent.form_id, origin.message_id
            )
        history = (
            None
            if origin.state.route in {DIRECTORY, ADMIN_DIRECTORY}
            else HistoryParams.model_validate(origin.state.params)
        )
        return await self.histories.show(
            Actor(intent.actor_id, intent.requires_admin),
            HistoryParams(
                ticket_id=intent.ticket_id,
                before=intent.message_id + 1,
                directory_token=origin.token if history is None else history.directory_token,
                presentation="native" if history is None else history.presentation,
            ),
            origin.message_id,
            parent_token=origin.token,
            replaces_token=origin.token,
            source=FormSource(intent.form_id),
        )

    async def tick(self) -> bool:
        healthy = await self.controls.tick()
        for intent in await self.intents.pending(now=self.clock()):
            try:
                await self.show(intent)
            except Exception:
                healthy = False
        return healthy
