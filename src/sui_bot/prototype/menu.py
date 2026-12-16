"""Menu assembly owns policy, rendering, administrative routes and root guards."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.features.repository import FeatureRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.menu.admin import MENU_CONFIRM, MENU_SETTINGS, MenuAdmin
from sui_bot.telegram.menu.guard import MenuEntryGuard
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from sui_bot.telegram.menu.middleware import MenuRefreshMiddleware
from sui_bot.telegram.menu.refresh import MenuRefresh
from sui_bot.telegram.menu.worker import MenuRefreshWorker
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher


@dataclass(frozen=True)
class MenuFeature:
    keyboard: MenuKeyboard
    admin: MenuAdmin
    guard: MenuEntryGuard
    refresh: MenuRefresh
    worker: MenuRefreshWorker
    middleware: MenuRefreshMiddleware

    def register(self, navigation: NavigationController) -> None:
        for route in (MENU_SETTINGS, MENU_CONFIRM):
            navigation.register(route, self.admin.act, requires_admin=True)


def compose_menu(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    trial_available: Callable[[int], Awaitable[bool]] | None = None,
) -> MenuFeature:
    content = ContentRepository(database)
    policy = FeatureRepository(database)
    administrator = settings.is_administrator
    allowed = settings.is_allowed_test_actor
    keyboard = MenuKeyboard(content, policy, administrator, trial_available)
    refresh = MenuRefresh(publisher.bot, content, keyboard, locks, inputs, allowed)
    return MenuFeature(
        keyboard,
        MenuAdmin(SqlCopy(content), policy, keyboard, publisher, administrator, refresh),
        MenuEntryGuard(content, policy, keyboard, allowed, refresh),
        refresh,
        MenuRefreshWorker(refresh),
        MenuRefreshMiddleware(refresh),
    )
