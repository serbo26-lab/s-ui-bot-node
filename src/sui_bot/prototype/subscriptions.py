"""Compose native paid reads without initializing databases or issuing requests."""

from collections.abc import Callable

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.storage.database import Database
from sui_bot.subscriptions.catalog import CustomerSubscriptions
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.views import SubscriptionViews
from sui_bot.trials.reading import TrialReads


def compose_subscriptions(
    database: Database,
    content: ContentRepository,
    publisher: ScreenPublisher,
    locks: ActorLocks,
    allowed: Callable[[int], bool],
    panel: NativePanelClient | None,
) -> SubscriptionController:
    reads = (
        CustomerSubscriptions(
            panel,
            CatalogMarkers(database),
            TrialReads(database, panel, panel.settings.key),
            ip_reader=panel,
            urls=panel,
        )
        if panel is not None
        else None
    )
    return SubscriptionController(
        SubscriptionViews(SqlCopy(content), reads, panel.settings.key if panel else ""),
        publisher,
        locks,
        allowed,
    )
