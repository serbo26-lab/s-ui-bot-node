"""Recheck current recipient access, role, ticket and exact notice binding before I/O."""

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.telegram.delivery.models import Job
from sui_bot.telegram.support.notices.models import CLEANUP, SCOPE, Notice
from sui_bot.telegram.support.notices.repository import NoticeRepository
from sui_bot.telegram.support.publication.publisher import HistoryPublisher


class NoticeAccess:
    def __init__(self, repository: NoticeRepository, histories: HistoryPublisher) -> None:
        self.repository, self.histories = repository, histories

    async def permitted(self, row: Notice) -> bool:
        access = self.histories.access
        if not access.allowed(row.actor_id) or (
            row.requires_admin and not access.administrator(row.actor_id)
        ):
            return False
        try:
            await self.histories.views.support.get(
                Actor(row.actor_id, row.requires_admin), row.ticket_id
            )
            if row.phase == "queued":
                return await self._prepared(row)
            if row.phase != "controls" or row.message_id is None:
                return False
            await self.histories.screens.navigation.resolve(
                callback_data(row.token, "close"),
                row.actor_id,
                row.actor_id,
                row.message_id,
                now=self.histories.clock(),
                administrator=access.administrator(row.actor_id),
            )
        except NavigationUnavailable, TicketUnavailable:
            return False
        return True

    async def _prepared(self, row: Notice) -> bool:
        async with (
            self.repository.database.connect() as connection,
            connection.execute(
                "SELECT 1 FROM navigation_views WHERE token=? AND actor_id=? AND chat_id=? "
                "AND message_id IS NULL AND closed_at IS NULL "
                "AND requires_admin=? AND expires_at>?",
                (
                    row.token,
                    row.actor_id,
                    row.actor_id,
                    row.requires_admin,
                    to_timestamp(self.histories.clock()),
                ),
            ) as cursor,
        ):
            return await cursor.fetchone() is not None

    async def eligible(self, job: Job) -> bool:
        if job.scope not in {SCOPE, CLEANUP}:
            return False
        row = await self.repository.by_job(job.id)
        if row.actor_id != job.recipient_id:
            return False
        if job.scope == CLEANUP:
            return await self.cleanup_permitted(row, job)
        selected = row.send_job if row.phase == "queued" else row.controls_job
        return selected == job.id and await self.permitted(row)

    async def cleanup_permitted(self, row: Notice, job: Job) -> bool:
        if row.phase != "superseded" or row.cleanup_job != job.id or row.message_id is None:
            return False
        async with (
            self.repository.database.connect() as connection,
            connection.execute(
                "SELECT active_token FROM navigation_messages WHERE actor_id=? AND chat_id=? "
                "AND message_id=?",
                (row.actor_id, row.actor_id, row.message_id),
            ) as cursor,
        ):
            current = await cursor.fetchone()
        return current is None or current[0] == row.token
