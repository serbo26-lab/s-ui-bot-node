"""Compose new trial issuance without native calls or background mutations."""

from collections.abc import Callable

from aiogram import Dispatcher

from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.trials.controller import TrialController
from sui_bot.telegram.trials.views import TrialViews
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.pruning import PruneTrials
from sui_bot.trials.worker import TrialHistoryWorker


def compose_trials(
    database: Database,
    panel: NativePanelClient | None,
    publisher: ScreenPublisher,
    subscriptions: SubscriptionController,
    locks: ActorLocks,
    allowed: Callable[[int], bool],
) -> TrialController:
    service = (
        TrialIssuance(database, panel, panel.settings.key, allowed) if panel is not None else None
    )
    return TrialController(
        TrialViews(SqlCopy(ContentRepository(database))),
        service,
        publisher,
        subscriptions,
        locks,
        allowed,
    )


def register_trial_history(
    dispatcher: Dispatcher, database: Database, panel: NativePanelClient | None
) -> None:
    if panel is not None:
        worker = TrialHistoryWorker(TrialHistory(database, panel, panel.settings.key))
        dispatcher.startup.register(worker.start)
        dispatcher.shutdown.register(worker.stop)
        if getattr(panel.settings, "conditional_client_writes", False):
            pruning = PruneTrials(database, panel)
            dispatcher.startup.register(pruning.start)
            dispatcher.shutdown.register(pruning.stop)
