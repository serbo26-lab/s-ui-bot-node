"""Refresh editable history bodies without replacing an in-progress reply form."""

from typing import TYPE_CHECKING

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.support.forms.refresh_store import SCOPE, InlineRefreshStore, InlineTarget
from sui_bot.telegram.support.publication.refresh_checks import skip

if TYPE_CHECKING:
    from sui_bot.telegram.support.publication.publisher import HistoryPublisher


class InlineHistoryRefresh:
    def __init__(self, histories: HistoryPublisher) -> None:
        self.histories = histories
        self.repository = InlineRefreshStore(histories.repository.database)
        self.runner = DeliveryRunner(
            histories.screens.bot, histories.delivery, self.eligible, clock=histories.clock
        )

    async def permitted(self, target: InlineTarget) -> bool:
        histories = self.histories
        access = histories.access
        if not access.allowed(target.actor_id) or (
            target.requires_admin and not access.administrator(target.actor_id)
        ):
            return False
        try:
            await histories.views.support.get(
                Actor(target.actor_id, target.requires_admin), target.ticket_id
            )
            await histories.screens.navigation.resolve(
                callback_data(target.token, "close"),
                target.actor_id,
                target.actor_id,
                target.message_id,
                now=histories.clock(),
                administrator=access.administrator(target.actor_id),
            )
        except NavigationUnavailable, TicketUnavailable:
            return False
        return True

    async def eligible(self, job: Job) -> bool:
        if job.scope != SCOPE:
            return False
        target = await self.repository.current(job, now=self.histories.clock())
        return (
            target is not None
            and target.actor_id == job.recipient_id
            and await self.permitted(target)
        )

    async def resume(self, job_id: str) -> None:
        histories = self.histories
        initial = await histories.delivery.get(job_id)
        async with histories.locks.hold(initial.recipient_id):
            job = await histories.delivery.recover(job_id, now=histories.clock())
            if await self.eligible(job):
                await self.runner.next(job_id)
            else:
                async with self.repository.database.transaction() as connection:
                    await store.discard_unstarted(connection, job_id, "inline_context_unavailable")

    async def tick(self) -> bool:
        histories, healthy = self.histories, True
        for job_id in await histories.delivery.due(SCOPE, now=histories.clock()):
            try:
                await self.resume(job_id)
            except Exception:
                healthy = False
        for target in await self.repository.changed(now=histories.clock()):
            async with histories.locks.hold(target.actor_id):
                try:
                    await self.refresh(target)
                except NavigationUnavailable, TicketUnavailable:
                    continue
                except Exception:
                    healthy = False
        return healthy

    async def refresh(self, target: InlineTarget) -> None:
        histories = self.histories
        if not await self.permitted(target):
            await skip(
                self.repository.database, target.token, target.revision, now=histories.clock()
            )
            return
        frame = await histories.views.build(
            Actor(target.actor_id, target.requires_admin), target.params, back=False
        )
        if frame.native() is None:
            await skip(
                self.repository.database, target.token, target.revision, now=histories.clock()
            )
            return
        job = await self.repository.enqueue(target, frame, now=histories.clock())
        if job is not None:
            await self.resume(job.id)
