"""Resume fixed original-input deletes through the shared delivery ledger."""

from typing import TYPE_CHECKING

from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.support.cleanup.proofs import PROVEN, SCOPE

if TYPE_CHECKING:
    from sui_bot.telegram.support.publication.publisher import HistoryPublisher


class OriginalInputCleanup:
    def __init__(self, histories: HistoryPublisher) -> None:
        self.histories = histories
        self.runner = DeliveryRunner(
            histories.screens.bot, histories.delivery, self.eligible, clock=histories.clock
        )

    async def eligible(self, job: Job) -> bool:
        access = self.histories.access
        if job.scope != SCOPE or not access.allowed(job.recipient_id):
            return False
        async with (
            self.histories.repository.database.connect() as connection,
            connection.execute(
                PROVEN + "AND s.actor_id=? AND EXISTS(SELECT 1 FROM support_input_cleanup c "
                "WHERE c.source_id=s.id AND c.job_id=? AND c.proof_token=p.view_token)",
                (job.recipient_id, job.id),
            ) as cursor,
        ):
            source = await cursor.fetchone()
        if source is None or (
            source["requires_admin"] and not access.administrator(job.recipient_id)
        ):
            return False
        try:
            await self.histories.views.support.get(
                Actor(job.recipient_id, bool(source["requires_admin"])), source["ticket_id"]
            )
        except TicketUnavailable:
            return False
        return True

    async def tick(self) -> bool:
        healthy = True
        histories = self.histories
        for job_id in await histories.delivery.due(SCOPE, now=histories.clock()):
            try:
                initial = await histories.delivery.get(job_id)
                async with histories.locks.hold(initial.recipient_id):
                    job = await histories.delivery.recover(job_id, now=histories.clock())
                    if await self.eligible(job):
                        await self.runner.next(job_id)
                    else:
                        async with histories.repository.database.transaction() as connection:
                            await store.discard_unstarted(
                                connection, job_id, "source_proof_unavailable"
                            )
            except Exception:
                healthy = False
        return healthy
