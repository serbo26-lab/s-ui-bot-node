"""Compose current reminder observations without constructing a sender or worker."""

from collections.abc import Awaitable, Callable

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.navigation.models import View
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.reading import ReminderSource
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.reminders.controller import ReminderController
from sui_bot.telegram.reminders.params import HOME, QUEUE
from sui_bot.telegram.reminders.views import ReminderViews
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.trials.reading import TrialReads


def compose_reminders(
    database: Database,
    publisher: ScreenPublisher,
    administrator: Callable[[int], bool],
    panel: NativePanelClient | None,
    restore_origin: Callable[[View, int], Awaitable[None]],
) -> ReminderController:
    queue = (
        ReminderQueue(
            ReminderSource(
                panel, CatalogMarkers(database), TrialReads(database, panel, panel.settings.key)
            ),
            database,
        )
        if panel is not None
        else None
    )
    return ReminderController(
        ReminderViews(SqlCopy(ContentRepository(database)), ReminderSettings(database), queue),
        publisher,
        administrator,
        restore_origin,
    )


def register_reminders(navigation: NavigationController, controller: ReminderController) -> None:
    for route in (HOME, QUEUE):
        navigation.register(route, controller.act, requires_admin=True)
