"""Assemble the dedicated test application without starting network intake."""

from datetime import UTC, datetime

from aiogram import Bot, Dispatcher

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.editing.interaction import FEATURE, FaqInputs, cancel_context
from sui_bot.faq.repository import FaqRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.copy import Copy
from sui_bot.prototype.handlers import router
from sui_bot.prototype.presenter import MENU, Presenter
from sui_bot.storage.database import Database
from sui_bot.telegram.customers import CustomerMiddleware
from sui_bot.telegram.faq.controller import FaqController
from sui_bot.telegram.faq.editing.controller import AdminFaqController
from sui_bot.telegram.faq.editing.draft_views import DraftViews
from sui_bot.telegram.faq.editing.params import CONFIRM, DRAFT, HOME, MANAGE, SETTINGS
from sui_bot.telegram.faq.editing.router import router as admin_faq_router
from sui_bot.telegram.faq.editing.screens import AdminFaqScreens
from sui_bot.telegram.faq.editing.tree_actions import TreeActions
from sui_bot.telegram.faq.editing.tree_views import TreeViews
from sui_bot.telegram.faq.editing.views import ManagementViews
from sui_bot.telegram.faq.router import router as faq_router
from sui_bot.telegram.faq.views import FAQ_VIEW, FaqViews
from sui_bot.telegram.input_lifecycle import InputExitMiddleware
from sui_bot.telegram.inputs import router as input_router
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.navigation import router as navigation_router
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.serialization import ActorIntake
from sui_bot.users.repository import CustomerRepository


def compose(bot: Bot, database: Database, settings: TelegramSettings) -> Dispatcher:
    copy = Copy(ContentRepository(database))
    dispatcher = Dispatcher()
    locks = ActorLocks()
    intake = ActorIntake(locks, settings.is_administrator)
    dispatcher.message.outer_middleware(intake)
    dispatcher.callback_query.outer_middleware(intake)
    customers = CustomerMiddleware(CustomerRepository(database), settings.is_administrator)
    dispatcher.message.outer_middleware(customers)
    dispatcher.callback_query.outer_middleware(customers)
    publisher = ScreenPublisher(bot, NavigationRepository(database))
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    edits = FaqInputs(inputs)

    async def cancel_input(actor_id: int, update_id: int) -> None:
        await inputs.cancel(actor_id, update_id, now=datetime.now(UTC))

    async def end_input(action: ResolvedAction) -> None:
        starts_input = action.view.state.route == MANAGE and action.name in {
            "title",
            "body",
            "url",
            "add_page",
            "add_link",
        }
        if action.view.state.route != DRAFT and action.name != "close" and not starts_input:
            if action.source_update_id is None:
                raise NavigationUnavailable()
            await cancel_input(action.view.actor_id, action.source_update_id)

    navigation = NavigationController(
        publisher,
        copy.repository,
        locks,
        settings.is_administrator,
        settings.is_administrator,
        before_action=end_input,
    )
    faq = FaqController(
        FaqViews(FaqRepository(database), copy.repository),
        publisher,
        locks,
        settings.is_administrator,
    )
    screens = AdminFaqScreens(
        ManagementViews(FaqRepository(database), copy.repository),
        TreeViews(FaqRepository(database), copy.repository),
        publisher,
        settings.is_administrator,
    )
    admin = AdminFaqController(screens, DraftViews(copy.repository), edits, locks)
    tree = TreeActions(screens)
    navigation.register(FAQ_VIEW, faq.act)
    for route in (HOME, MANAGE, DRAFT):
        navigation.register(route, admin.act, requires_admin=True)
    for route in (SETTINGS, CONFIRM):
        navigation.register(route, tree.act, requires_admin=True)
    dispatcher.message.outer_middleware(
        InputExitMiddleware(
            copy.repository,
            tuple("menu." + key for key in (*MENU, "admin")),
            locks,
            cancel_input,
            settings.is_administrator,
        )
    )
    dispatcher.include_router(navigation_router(navigation))
    dispatcher.include_router(admin_faq_router(admin))
    dispatcher.include_router(faq_router(faq))
    dispatcher.include_router(
        input_router(inputs, settings.is_administrator, {FEATURE: admin.capture})
    )
    dispatcher.include_router(router(Presenter(bot, copy), settings))
    return dispatcher
