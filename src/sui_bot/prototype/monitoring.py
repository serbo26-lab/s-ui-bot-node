"""Assemble the read-only business card from the shared registry and content repository."""

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.monitoring.repository import Monitoring
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.monitoring.controller import MonitoringController
from sui_bot.telegram.monitoring.views import MonitoringViews
from sui_bot.telegram.screens import ScreenPublisher


def compose_monitoring(
    database: Database, publisher: ScreenPublisher, settings: TelegramSettings
) -> MonitoringController:
    return MonitoringController(
        MonitoringViews(
            Monitoring(database, settings.administrators), SqlCopy(ContentRepository(database))
        ),
        publisher,
        settings.is_administrator,
    )
