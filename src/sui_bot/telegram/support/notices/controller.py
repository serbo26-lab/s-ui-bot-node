"""Open reuses the known notice message and existing complete history workflow."""

from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.support.models import TicketUnavailable
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.support.notices.history import NoticeHistory
from sui_bot.telegram.support.notices.models import NoticeUnavailable
from sui_bot.telegram.support.notices.publisher import NoticePublisher
from sui_bot.telegram.support.notices.source import NoticeSource
from sui_bot.telegram.support.params import HistoryParams


class NoticeController:
    def __init__(self, browser: SupportController, notices: NoticePublisher) -> None:
        self.browser, self.notices = browser, notices
        self.history = NoticeHistory(browser.histories, browser.directories)

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        actor = self.browser.actor(action.view)
        try:
            row = await self.notices.repository.by_token(action.view.token)
            if (
                row.actor_id != actor.user_id
                or row.requires_admin != actor.administrator
                or row.message_id != message_id
            ):
                raise NavigationUnavailable()
            if action.name == "close":
                await self.browser.publisher.close(
                    data,
                    actor.user_id,
                    message_id,
                    now=self.browser.histories.clock(),
                    administrator=self.browser.administrator(actor.user_id),
                )
                await self.notices.repository.dismiss(row)
                return None
            if action.name != "open":
                raise NavigationUnavailable()
            previous = await self.history.previous(actor, row.ticket_id)
            directory = await self.history.directory(actor, previous, action.view)
            publication = await self.browser.histories.show(
                actor,
                HistoryParams(
                    ticket_id=row.ticket_id,
                    directory_token=directory.token,
                    presentation=previous.params.presentation if previous is not None else "native",
                ),
                message_id,
                parent_token=directory.token,
                replaces_token=previous.token if previous is not None else None,
                source=NoticeSource(row.id, directory),
            )
            if publication.phase in {"failed", "ambiguous", "abandoned"}:
                return await self.browser.directories.copy.text("support.history.failed")
        except NoticeUnavailable, TicketUnavailable:
            return await self.browser.directories.copy.text("support.unavailable")
        return None
