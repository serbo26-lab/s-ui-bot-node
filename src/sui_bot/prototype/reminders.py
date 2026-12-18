"""Compose one reminder block through shared content, access, navigation and delivery."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial

from aiogram import Bot, Dispatcher

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.reminders.editing import ReminderPolicyEdits
from sui_bot.reminders.form_store import FEATURE, cancel_context
from sui_bot.reminders.history import ReminderHistory
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.reading import ReminderSource
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.reminders.templates import TEMPLATES
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.reminders.controller import ReminderController
from sui_bot.telegram.reminders.delivery_controller import SEND, ReminderDeliveryController
from sui_bot.telegram.reminders.history_views import HISTORY, STATISTICS, ReminderHistoryViews
from sui_bot.telegram.reminders.notice_controller import ReminderNoticeController
from sui_bot.telegram.reminders.params import HOME, QUEUE
from sui_bot.telegram.reminders.policy_controller import ReminderPolicyController
from sui_bot.telegram.reminders.policy_views import FORM, SETTINGS, STAGE, ReminderPolicyViews
from sui_bot.telegram.reminders.rendering import ReminderRenderer
from sui_bot.telegram.reminders.sending import NOTICE, ReminderDeliveries
from sui_bot.telegram.reminders.template_controller import ReminderTemplateController
from sui_bot.telegram.reminders.template_views import DIRECTORY as TEMPLATE_DIRECTORY
from sui_bot.telegram.reminders.template_views import ReminderTemplateViews
from sui_bot.telegram.reminders.views import ReminderViews
from sui_bot.telegram.reminders.worker import ReminderWorker
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.templates import TemplatePreview
from sui_bot.trials.reading import TrialReads
from sui_bot.users.availability import KnownUsers


@dataclass(frozen=True)
class ReminderFeature:
    browser: ReminderController
    policy: ReminderPolicyController
    templates: ReminderTemplateController
    delivery: ReminderDeliveryController
    notice: ReminderNoticeController
    worker: ReminderWorker | None


@dataclass(frozen=True)
class ReminderContext:
    publisher: ScreenPublisher
    settings: TelegramSettings
    inputs: InputCoordinator
    locks: ActorLocks
    restore_origin: Callable[[View, int], Awaitable[None]]
    open_text: Callable[[View, str, int], Awaitable[None]]
    subscriptions: SubscriptionController
    restrictions: Restrictions


def reminder_previews(database: Database, bot: Bot) -> dict[str, TemplatePreview]:
    renderer = ReminderRenderer(
        SqlCopy(ContentRepository(database)), bot, ReminderSettings(database)
    )
    return {key: partial(renderer.preview, key) for key in TEMPLATES}


def compose_reminders(
    database: Database,
    panel: NativePanelClient | None,
    context: ReminderContext,
) -> ReminderFeature:
    publisher, administrator = context.publisher, context.settings.is_administrator
    inputs, locks = context.inputs, context.locks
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

    recipients = KnownUsers(database)

    async def allowed(actor: int) -> bool:
        return (
            context.settings.allows_customer(actor)
            and await recipients.can_message(actor)
            and not (await context.restrictions.read(actor)).blocked
        )

    sender = (
        ReminderDeliveries(database, queue, publisher, allowed, administrator=administrator)
        if queue is not None
        else None
    )

    if sender is not None:
        sender.commerce = context.subscriptions.commerce is not None

    async def open_settings(action: ResolvedAction, message: int) -> str | None:
        return await policy.open(action, message)

    async def open_templates(action: ResolvedAction, message: int) -> str | None:
        return await templates.open(action, message)

    async def open_delivery(action: ResolvedAction, message: int) -> str | None:
        return await delivery.open(action, message)

    browser = ReminderController(
        ReminderViews(copy, ReminderSettings(database), queue),
        publisher,
        administrator,
        context.restore_origin,
        {
            "settings": open_settings,
            "templates": open_templates,
            **dict.fromkeys(
                ("send_check", "history_sent", "history_errors", "history_runs", "statistics"),
                open_delivery,
            ),
        },
    )
    policy = ReminderPolicyController(
        ReminderPolicyViews(copy, ReminderPolicyEdits(inputs, administrator)),
        publisher,
        administrator,
        locks,
        browser.restore,
    )
    templates = ReminderTemplateController(
        ReminderTemplateViews(copy), publisher, administrator, browser.restore, context.open_text
    )
    delivery = ReminderDeliveryController(
        ReminderHistoryViews(copy, ReminderHistory(database)),
        sender,
        publisher,
        administrator,
        browser.restore,
    )
    return ReminderFeature(
        browser,
        policy,
        templates,
        delivery,
        ReminderNoticeController(sender, context.subscriptions),
        ReminderWorker(sender) if sender is not None else None,
    )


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
    navigation.register(TEMPLATE_DIRECTORY, feature.templates.act, requires_admin=True)
    for route in (HISTORY, STATISTICS, SEND):
        navigation.register(route, feature.delivery.act, requires_admin=True)
    navigation.register(NOTICE, feature.notice.act)


def register_reminder_worker(dispatcher: Dispatcher, feature: ReminderFeature) -> None:
    if feature.worker is not None:
        dispatcher.startup.register(feature.worker.start)
        dispatcher.shutdown.register(feature.worker.stop)
