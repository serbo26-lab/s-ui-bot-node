"""Explicit feature assembly and entry-action delegation."""

from dataclasses import dataclass

from sui_bot.navigation.models import ResolvedAction
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.support.lifecycle import LifecycleController
from sui_bot.telegram.support.notices.controller import NoticeController
from sui_bot.telegram.support.publication.worker import PublicationWorker
from sui_bot.telegram.support.search import SearchController


@dataclass(frozen=True)
class SupportFeature:
    browser: SupportController
    worker: PublicationWorker
    search: SearchController
    lifecycle: LifecycleController
    notices: NoticeController

    async def act(self, action: ResolvedAction, data: str, message_id: int) -> str | None:
        if action.name == "search":
            return await self.search.begin(action, data, message_id)
        if action.name in {"close_ticket", "reopen_ticket"}:
            return await self.lifecycle.begin(action, data, message_id)
        return await self.browser.act(action, data, message_id)
