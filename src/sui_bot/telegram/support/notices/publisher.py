"""Resolve and deliver counterpart notices without treating history edits as alerts."""

from collections.abc import Callable, Iterable

from sui_bot.support.models import Actor
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.support.notices.access import NoticeAccess
from sui_bot.telegram.support.notices.models import CLEANUP, Notice, PreparedNotice
from sui_bot.telegram.support.notices.repository import NoticeRepository
from sui_bot.telegram.support.notices.transitions import NoticeTransitions
from sui_bot.telegram.support.notices.views import NoticeViews
from sui_bot.telegram.support.publication.publisher import HistoryPublisher


class NoticePublisher:
    def __init__(
        self, histories: HistoryPublisher, administrators: Callable[[], Iterable[int]]
    ) -> None:
        self.histories, self.administrators = histories, administrators
        self.repository = NoticeRepository(histories.repository.database)
        self.transitions = NoticeTransitions(self.repository.database)
        self.views = NoticeViews(histories.views.support, histories.views.copy)
        self.access = NoticeAccess(self.repository, histories)
        self.runner = DeliveryRunner(
            histories.screens.bot, histories.delivery, self.access.eligible, clock=histories.clock
        )

    async def resolve(self) -> bool:
        healthy = True
        for intent in await self.repository.unresolved():
            try:
                recipients = (
                    sorted(set(self.administrators()) - {intent.sender_id})
                    if intent.audience == "administrators"
                    else [intent.owner_id]
                )
                plans = []
                for recipient in recipients:
                    access = self.histories.access
                    administrative = intent.audience == "administrators"
                    if not access.allowed(recipient) or (
                        administrative and not access.administrator(recipient)
                    ):
                        continue
                    actor = Actor(recipient, administrative)
                    screen = await self.views.build(intent, actor)
                    view = await self.histories.screens.prepare(
                        recipient,
                        screen,
                        now=self.histories.clock(),
                        requires_admin=administrative,
                        administrator=access.administrator(recipient),
                    )
                    plans.append(PreparedNotice(view, screen))
                await self.repository.resolve(intent, tuple(plans), now=self.histories.clock())
            except Exception:
                healthy = False
        return healthy

    async def resume(self, identifier: int) -> Notice:
        initial = await self.repository.get(identifier)
        async with self.histories.locks.hold(initial.actor_id):
            for _ in range(3):
                row = await self.repository.get(identifier)
                if row.phase not in {"queued", "controls"}:
                    return row
                selected = await self._step(row)
                if selected.phase == row.phase:
                    return selected
            return await self.repository.get(identifier)

    async def _step(self, row: Notice) -> Notice:
        job_id = row.send_job if row.phase == "queued" else row.controls_job
        if job_id is None:
            raise RuntimeError("A pending notification has no selected delivery job")
        job = await self.histories.delivery.recover(job_id, now=self.histories.clock())
        if job.phase in {"failed", "ambiguous"}:
            return await self.transitions.terminal(row.id, now=self.histories.clock())
        if not await self.access.permitted(row):
            return await self.transitions.terminal(row.id, now=self.histories.clock(), denied=True)
        outcome = await self.runner.next(job_id)
        if outcome.phase == "done":
            if row.phase == "queued":
                return await self.transitions.controls(row.id, now=self.histories.clock())
            return await self.transitions.activate(row.id, now=self.histories.clock())
        if outcome.phase in {"failed", "ambiguous"}:
            return await self.transitions.terminal(row.id, now=self.histories.clock())
        return await self.repository.get(row.id)

    async def cleanup(self) -> bool:
        healthy = True
        for job_id in await self.histories.delivery.due(CLEANUP, now=self.histories.clock()):
            try:
                row = await self.repository.by_job(job_id)
                async with self.histories.locks.hold(row.actor_id):
                    job = await self.histories.delivery.recover(job_id, now=self.histories.clock())
                    if await self.access.cleanup_permitted(row, job):
                        await self.runner.next(job_id)
                    else:
                        async with self.repository.database.transaction() as connection:
                            await store.discard_unstarted(connection, job_id, "ui_target_reused")
            except Exception:
                healthy = False
        return healthy

    async def tick(self) -> bool:
        healthy = await self.resolve()
        for row in await self.repository.pending(now=self.histories.clock()):
            try:
                await self.resume(row.id)
            except Exception:
                healthy = False
        return await self.cleanup() and healthy
