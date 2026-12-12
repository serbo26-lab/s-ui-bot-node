"""Compose the support browser without starting its recovery worker."""

from datetime import UTC, datetime

from aiogram import Bot

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.storage.database import Database
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.controller import SupportController
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.directory import DirectoryViews
from sui_bot.telegram.support.history import HistoryViews
from sui_bot.telegram.support.publication.publisher import HistoryPublisher
from sui_bot.telegram.support.publication.worker import PublicationWorker


def support_browser(
    bot: Bot,
    database: Database,
    settings: TelegramSettings,
    publisher: ScreenPublisher,
    locks: ActorLocks,
) -> tuple[SupportController, PublicationWorker]:
    content = ContentRepository(database)
    support = SupportRepository(database)
    copy = SupportCopy(content)
    histories = HistoryPublisher(
        bot,
        publisher,
        HistoryViews(support, copy),
        support,
        locks,
        settings.is_administrator,
        settings.is_administrator,
    )

    async def restore(origin: View, message_id: int) -> None:
        if origin.state.route != HOME or not settings.is_administrator(origin.actor_id):
            raise NavigationUnavailable()
        await publisher.show(
            origin.actor_id,
            await home_screen(content),
            now=datetime.now(UTC),
            parent_token=origin.parent_token,
            message_id=message_id,
            requires_admin=True,
            administrator=True,
        )

    return (
        SupportController(
            DirectoryViews(support, copy),
            histories,
            publisher,
            locks,
            settings.is_administrator,
            settings.is_administrator,
            restore,
        ),
        PublicationWorker(histories),
    )
