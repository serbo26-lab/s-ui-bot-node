"""Compose current reminder observations without constructing a sender or worker."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.reminders.editing import ReminderPolicyEdits
from sui_bot.reminders.form_store import FEATURE, cancel_context
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.reading import ReminderSource
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.reminders.controller import ReminderController
from sui_bot.telegram.reminders.params import HOME, QUEUE
from sui_bot.telegram.reminders.policy_controller import ReminderPolicyController
from sui_bot.telegram.reminders.policy_views import FORM, SETTINGS, STAGE, ReminderPolicyViews
from sui_bot.telegram.reminders.views import ReminderViews
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.trials.reading import TrialReads


@dataclass(frozen=True)
class ReminderFeature:
    browser: ReminderController
    policy: ReminderPolicyController


def compose_reminders(
    database: Database,
    publisher: ScreenPublisher,
    administrator: Callable[[int], bool],
    panel: NativePanelClient | None,
    restore_origin: Callable[[View, int], Awaitable[None]],
    inputs: InputCoordinator,
    locks: ActorLocks,
) -> ReminderFeature:
    inputs.register(FEATURE, cancel_context)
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
    copy = SqlCopy(ContentRepository(database))

    async def open_settings(action: ResolvedAction, message: int) -> str | None:
        return await policy.open(action, message)

    browser = ReminderController(
        ReminderViews(copy, ReminderSettings(database), queue),
        publisher,
        administrator,
        restore_origin,
        open_settings,
    )
    policy = ReminderPolicyController(
        ReminderPolicyViews(copy, ReminderPolicyEdits(inputs, administrator)),
        publisher,
        administrator,
        locks,
        browser.restore,
    )
    return ReminderFeature(browser, policy)


def register_reminders(navigation: NavigationController, feature: ReminderFeature) -> None:
    for route in (HOME, QUEUE):
        navigation.register(route, feature.browser.act, requires_admin=True)
    navigation.register(
        SETTINGS,
        feature.policy.act,
        requires_admin=True,
        input_actions=frozenset({"paid", "trial"}),
    )
    navigation.register(
        STAGE,
        feature.policy.act,
        requires_admin=True,
        input_actions=frozenset({"toggle", "days", "hours"}),
    )
    navigation.register(FORM, feature.policy.act, requires_admin=True, preserves_input=True)
