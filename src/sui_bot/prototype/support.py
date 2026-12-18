"""Compose the support browser without starting its recovery worker."""

from datetime import UTC, datetime

from aiogram import Bot

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.storage.database import Database
from sui_bot.support.forms.interaction import SupportInputs
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.admin.home import HOME, home_screen
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.closure import SupportClosure
from sui_bot.telegram.support.controller import ExternalRestore, ShowMenu, SupportController
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.directory import DirectoryViews
from sui_bot.telegram.support.feature import SupportFeature
from sui_bot.telegram.support.forms.controller import FormController
from sui_bot.telegram.support.forms.presenter import SenderPresenter
from sui_bot.telegram.support.forms.views import FormViews
from sui_bot.telegram.support.history import HistoryViews
from sui_bot.telegram.support.lifecycle import LifecycleController
from sui_bot.telegram.support.notices.controller import NoticeController
from sui_bot.telegram.support.notices.publisher import NoticePublisher
from sui_bot.telegram.support.publication.publisher import HistoryPublisher
from sui_bot.telegram.support.publication.worker import PublicationWorker
from sui_bot.telegram.support.search import SearchController


def compose_support(
    bot: Bot,
    database: Database,
    settings: TelegramSettings,
    publisher: ScreenPublisher,
    locks: ActorLocks,
    inputs: InputCoordinator,
    *,
    show_menu: ShowMenu,
    open_profile: ActionHandler | None = None,
    restore_external: ExternalRestore | None = None,
) -> SupportFeature:
    content = ContentRepository(database)
    support = SupportRepository(database)
    copy = SupportCopy(content)
    histories = HistoryPublisher(
        bot,
        publisher,
        HistoryViews(support, copy, profile_available=open_profile is not None),
        support,
        locks,
        settings.allows_customer,
        settings.is_administrator,
    )
    sender = SenderPresenter(
        histories,
        settings.allows_customer,
        settings.is_administrator,
        lambda: datetime.now(UTC),
    )
    forms = FormController(
        SupportInputs(inputs),
        FormViews(copy),
        publisher,
        sender,
        locks,
        settings.allows_customer,
        settings.is_administrator,
    )

    async def restore(origin: View, message_id: int) -> None:
        if origin.state.route != HOME and restore_external is not None:
            await restore_external(origin, message_id)
            return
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

    browser = SupportController(
        DirectoryViews(support, copy),
        histories,
        publisher,
        locks,
        settings.allows_customer,
        settings.is_administrator,
        restore,
        forms,
        open_profile=open_profile,
        show_menu=show_menu,
    )
    notices = NoticePublisher(histories, lambda: settings.administrators)
    return SupportFeature(
        browser,
        PublicationWorker(
            histories,
            before_tick=sender.tick,
            maintenance=SupportClosure(support).tick,
            notifications=notices.tick,
        ),
        SearchController(browser, inputs),
        LifecycleController(browser),
        NoticeController(browser, notices),
    )
