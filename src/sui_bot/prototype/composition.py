"""Assemble the shared application without starting network intake."""

from datetime import UTC, datetime

from aiogram import Bot, Dispatcher

from sui_bot.broadcasts.store import FEATURE as BROADCAST_INPUT
from sui_bot.catalog.binding.interaction import FEATURE as GROUP_INPUT
from sui_bot.catalog.binding.maintenance import Maintenance
from sui_bot.catalog.binding.store import cancel_context as cancel_group
from sui_bot.catalog.binding.transfers import Transfers
from sui_bot.catalog.editing.interaction import FEATURE as CATALOG_INPUT
from sui_bot.catalog.editing.store import cancel_context as cancel_catalog
from sui_bot.catalog.periods.interaction import FEATURE as PERIOD_INPUT
from sui_bot.catalog.periods.store import cancel_context as cancel_period
from sui_bot.config import TelegramSettings
from sui_bot.content.editing.interaction import FEATURE as TEXT_INPUT
from sui_bot.content.editing.store import cancel_context as cancel_text
from sui_bot.content.repository import ContentRepository
from sui_bot.direct_messages.store import FEATURE as DIRECT_MESSAGE_INPUT
from sui_bot.external_sources import form_store as source_forms
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.faq.editing.interaction import FEATURE, FaqInputs, cancel_context
from sui_bot.faq.repository import FaqRepository
from sui_bot.information.contacts import PublicContacts
from sui_bot.information.editing.interaction import FEATURE as INFORMATION_INPUT
from sui_bot.information.editing.store import cancel_context as cancel_information
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.monitoring.events import Observations
from sui_bot.navigation.models import NavigationUnavailable, ResolvedAction, View
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.orders.access.reversal import Corrections
from sui_bot.orders.access.review import AccessReviews
from sui_bot.profiles.repository import ProfileRepository
from sui_bot.prototype.broadcasts import compose_broadcasts
from sui_bot.prototype.catalog import CatalogFeature, compose_catalog
from sui_bot.prototype.copy import Copy
from sui_bot.prototype.customer_shortcuts import wire_customer_shortcuts
from sui_bot.prototype.direct_messages import compose_direct_messages
from sui_bot.prototype.external_sources import compose_sources
from sui_bot.prototype.handlers import router
from sui_bot.prototype.information import InformationFeature, compose_information
from sui_bot.prototype.menu import compose_menu
from sui_bot.prototype.monitoring import compose_monitoring
from sui_bot.prototype.presenter import MENU, Presenter
from sui_bot.prototype.profile_returns import restore_profile_source
from sui_bot.prototype.proxies import compose_proxies
from sui_bot.prototype.reminders import (
    ReminderContext,
    compose_reminders,
    register_reminder_worker,
    register_reminders,
    reminder_previews,
)
from sui_bot.prototype.subscriptions import compose_subscriptions
from sui_bot.prototype.support import compose_support
from sui_bot.prototype.texts import compose_texts, restore_text_source
from sui_bot.prototype.trial_settings import compose_trial_settings, register_trial_settings
from sui_bot.prototype.trials import compose_trials, register_trial_history
from sui_bot.prototype.users import compose_users
from sui_bot.reminders.form_store import FEATURE as REMINDER_INPUT
from sui_bot.restrictions.editing import RestrictionEdits
from sui_bot.restrictions.form_store import FEATURE as RESTRICTION_INPUT
from sui_bot.restrictions.form_store import cancel_context as cancel_restriction
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.database import Database
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.forms.store import FEATURE as SUPPORT_INPUT
from sui_bot.support.forms.store import cancel_context as cancel_support
from sui_bot.support.models import Actor
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram import local_editor, remark_editor
from sui_bot.telegram.access_notices import AccessNotices
from sui_bot.telegram.accounts import controller as account_ui
from sui_bot.telegram.accounts.history import RECOVER, STAFF_ARCHIVE, STAFF_ENTRY
from sui_bot.telegram.accounts.history import SEARCH as PAYMENT_SEARCH
from sui_bot.telegram.accounts.modes import MODES, ReferralModes
from sui_bot.telegram.admin.home import HOME, AdminHome
from sui_bot.telegram.admin.home import router as admin_router
from sui_bot.telegram.broadcasts.params import FORM as BROADCAST_FORM
from sui_bot.telegram.catalog.checkout import CheckoutServices
from sui_bot.telegram.catalog.groups.params import GROUP_FORM, GROUPS, TRANSFER
from sui_bot.telegram.catalog.params import DIRECTORY as CATALOG_DIRECTORY
from sui_bot.telegram.catalog.params import FORM as CATALOG_FORM
from sui_bot.telegram.catalog.params import OFFER as CATALOG_OFFER
from sui_bot.telegram.catalog.params import PERIOD, PERIOD_FORM, PERIODS
from sui_bot.telegram.catalog.params import REMOVE as CATALOG_REMOVE
from sui_bot.telegram.catalog.params import SALES as CATALOG_SALES
from sui_bot.telegram.catalog.params import VISIBILITY as CATALOG_VISIBILITY
from sui_bot.telegram.catalog.preview import PREVIEW as CATALOG_PREVIEW
from sui_bot.telegram.catalog.preview import SALE_CARD
from sui_bot.telegram.catalog.public import PUBLIC as PUBLIC_CATALOG
from sui_bot.telegram.catalog.public import router as storefront_router
from sui_bot.telegram.catalog.window import WINDOW, RenewalWindow
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.customers import CustomerMiddleware
from sui_bot.telegram.direct_messages.params import FORM as DIRECT_MESSAGE_FORM
from sui_bot.telegram.faq import instructions
from sui_bot.telegram.faq.controller import FaqController
from sui_bot.telegram.faq.editing.controller import AdminFaqController
from sui_bot.telegram.faq.editing.draft_views import DraftViews
from sui_bot.telegram.faq.editing.params import CONFIRM, DRAFT, MANAGE, SETTINGS
from sui_bot.telegram.faq.editing.screens import AdminFaqScreens
from sui_bot.telegram.faq.editing.tree_actions import TreeActions
from sui_bot.telegram.faq.editing.tree_views import TreeViews
from sui_bot.telegram.faq.editing.views import ManagementViews
from sui_bot.telegram.faq.router import router as faq_router
from sui_bot.telegram.faq.views import FAQ_VIEW, FaqViews
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.information.controller import router as information_router
from sui_bot.telegram.information.link_params import DETAIL as INFORMATION_LINK
from sui_bot.telegram.information.link_params import DIRECTORY as INFORMATION_LINKS
from sui_bot.telegram.information.link_params import FORM as INFORMATION_LINK_FORM
from sui_bot.telegram.information.params import ADMIN as INFORMATION_ADMIN
from sui_bot.telegram.information.params import CONFIRM as INFORMATION_CONFIRM
from sui_bot.telegram.information.params import FEEDBACK as INFORMATION_FEEDBACK
from sui_bot.telegram.information.params import PUBLIC as INFORMATION_PUBLIC
from sui_bot.telegram.input_lifecycle import InputExitMiddleware
from sui_bot.telegram.inputs import router as input_router
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.monitoring.tracking import EntryObservations
from sui_bot.telegram.monitoring.views import ROUTE as MONITORING_ROUTE
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.navigation import router as navigation_router
from sui_bot.telegram.payment_notices import PaymentNotices
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.profiles.views import PROFILE, ProfileViews
from sui_bot.telegram.proxies.public import router as proxies_router
from sui_bot.telegram.refund_notices import RefundNotices
from sui_bot.telegram.reminders.template_views import DIRECTORY as REMINDER_TEMPLATE_DIRECTORY
from sui_bot.telegram.restrictions.forms import RestrictionForms
from sui_bot.telegram.restrictions.guard import RestrictionGuard
from sui_bot.telegram.restrictions.views import FORM as RESTRICTION_FORM
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.serialization import ActorIntake
from sui_bot.telegram.subscriptions.commerce import OPTIONS, VERIFY, AccessController
from sui_bot.telegram.subscriptions.controller import SubscriptionController
from sui_bot.telegram.subscriptions.editor import NoteEditor
from sui_bot.telegram.subscriptions.notes import NOTE as SUB_NOTE
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS, SubscriptionParams
from sui_bot.telegram.subscriptions.router import router as subscriptions_router
from sui_bot.telegram.support.feature import SupportFeature
from sui_bot.telegram.support.forms.albums import router as album_router
from sui_bot.telegram.support.forms.views import ADMIN_FORM, FORM
from sui_bot.telegram.support.lifecycle import ADMIN_CONFIRM
from sui_bot.telegram.support.lifecycle import CONFIRM as SUPPORT_CONFIRM
from sui_bot.telegram.support.notices.models import ADMIN_NOTICE, NOTICE
from sui_bot.telegram.support.params import (
    ADMIN_DIRECTORY,
    ADMIN_HISTORY,
    DIRECTORY,
    HISTORY,
    DirectoryParams,
)
from sui_bot.telegram.support.profile import SupportProfileEntry
from sui_bot.telegram.support.router import router as support_router
from sui_bot.telegram.support.search import ADMIN_SEARCH, SEARCH
from sui_bot.telegram.support.search import FEATURE as SUPPORT_SEARCH
from sui_bot.telegram.texts.params import DIRECTORY as TEXT_DIRECTORY
from sui_bot.telegram.texts.params import FORM as TEXT_FORM
from sui_bot.telegram.texts.params import SLOT as TEXT_SLOT
from sui_bot.telegram.trials.router import router as trials_router
from sui_bot.telegram.trials.views import TRIAL
from sui_bot.telegram.users.params import DIRECTORY as USER_DIRECTORY
from sui_bot.telegram.users.params import FEATURE as USER_SEARCH_INPUT
from sui_bot.telegram.users.params import SEARCH as USER_SEARCH
from sui_bot.telegram_proxies.form_store import FEATURE as PROXY_INPUT
from sui_bot.telegram_proxies.form_store import cancel_context as cancel_proxy
from sui_bot.trials.settings_store import FEATURE as TRIAL_SETTINGS_INPUT
from sui_bot.trials.settings_store import cancel_context as cancel_trial_settings
from sui_bot.users.repository import CustomerRepository


def register_support(navigation: NavigationController, support_feature: SupportFeature) -> None:
    support = support_feature.browser
    for route in (DIRECTORY, HISTORY, ADMIN_DIRECTORY, ADMIN_HISTORY):
        navigation.register(
            route,
            support_feature.act,
            requires_admin=route in {ADMIN_DIRECTORY, ADMIN_HISTORY},
            input_actions=frozenset({"create", "reply", "note", "search"}),
        )
    for form_route in (FORM, ADMIN_FORM):
        navigation.register(
            form_route,
            support.forms.cancel,
            requires_admin=form_route == ADMIN_FORM,
            preserves_input=True,
        )
    for selected in (SUPPORT_CONFIRM, ADMIN_CONFIRM):
        navigation.register(
            selected, support_feature.lifecycle.act, requires_admin=selected == ADMIN_CONFIRM
        )
    for selected in (NOTICE, ADMIN_NOTICE):
        navigation.register(
            selected, support_feature.notices.act, requires_admin=selected == ADMIN_NOTICE
        )
    for selected in (SEARCH, ADMIN_SEARCH):
        navigation.register(
            selected,
            support_feature.search.cancel,
            requires_admin=selected == ADMIN_SEARCH,
            preserves_input=True,
        )


def register_information(navigation: NavigationController, information: InformationFeature) -> None:
    for selected in (INFORMATION_PUBLIC, INFORMATION_FEEDBACK):
        navigation.register(selected, information.browser.act)
    for selected in (INFORMATION_ADMIN, INFORMATION_CONFIRM):
        navigation.register(selected, information.admin.act, requires_admin=True)
    for selected in (INFORMATION_LINKS, INFORMATION_LINK):
        navigation.register(
            selected,
            information.links.act,
            requires_admin=True,
            input_actions=frozenset({"add", "label", "url", "visibility", "remove", "up", "down"}),
        )
    navigation.register(
        INFORMATION_LINK_FORM, information.forms.act, requires_admin=True, preserves_input=True
    )


def register_commerce(
    navigation: NavigationController,
    database: Database,
    settings: TelegramSettings,
    panel: NativePanelClient | None,
    catalog: CatalogFeature,
    subscriptions: SubscriptionController,
) -> None:
    if panel is not None and catalog.checkout is not None:
        changes = AccessController(
            AccessReviews(database, panel, panel.settings.key, settings.allows_customer),
            subscriptions,
            catalog.checkout,
        )

        async def commercial(action: ResolvedAction, data: str, message_id: int) -> str | None:
            if action.name == "buy":
                await catalog.storefront.open_directory(action.view.actor_id)
                return None
            return await changes.act(action, data, message_id)

        subscriptions.commerce = commercial
        subscriptions.views.commerce = True
        catalog.checkout.restore_access = changes.restore
        navigation.register(OPTIONS, changes.act)
        navigation.register(VERIFY, changes.act)


def compose(
    bot: Bot,
    database: Database,
    settings: TelegramSettings,
    *,
    panel: NativePanelClient | None = None,
    public_contacts: PublicContacts | None = None,
    checkout: CheckoutServices | None = None,
    source_trust: SourceTrust | None = None,
) -> Dispatcher:
    copy = Copy(ContentRepository(database))
    dispatcher = Dispatcher()
    locks = ActorLocks()
    intake = ActorIntake(locks, settings.allows_customer, database)
    dispatcher.message.outer_middleware(intake)
    dispatcher.callback_query.outer_middleware(intake)
    customers = CustomerMiddleware(CustomerRepository(database), settings.allows_customer)
    dispatcher.message.outer_middleware(customers)
    dispatcher.callback_query.outer_middleware(customers)
    restrictions = Restrictions(database, settings.is_administrator)
    restriction_guard = RestrictionGuard(restrictions, copy.repository, bot)
    dispatcher.message.outer_middleware(restriction_guard)
    dispatcher.callback_query.outer_middleware(restriction_guard)
    observed_entries = EntryObservations(
        Observations(database), settings.allows_customer, copy.repository, bot
    )
    dispatcher.message.middleware(observed_entries)
    dispatcher.callback_query.middleware(observed_entries)
    publisher = ScreenPublisher(bot, NavigationRepository(database))
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    inputs.register(SUPPORT_INPUT, cancel_support)
    inputs.register(SUPPORT_SEARCH)
    inputs.register(CATALOG_INPUT, cancel_catalog)
    inputs.register(PERIOD_INPUT, cancel_period)
    inputs.register(GROUP_INPUT, cancel_group)
    inputs.register(TEXT_INPUT, cancel_text)
    inputs.register(INFORMATION_INPUT, cancel_information)
    inputs.register(RESTRICTION_INPUT, cancel_restriction)
    inputs.register(TRIAL_SETTINGS_INPUT, cancel_trial_settings)
    inputs.register(PROXY_INPUT, cancel_proxy)
    inputs.register(source_forms.FEATURE, source_forms.cancel_context)
    edits = FaqInputs(inputs)

    async def cancel_input(actor_id: int, update_id: int) -> None:
        await inputs.cancel(actor_id, update_id, now=datetime.now(UTC))

    async def end_input(action: ResolvedAction) -> None:
        if action.source_update_id is None:
            raise NavigationUnavailable()
        await cancel_input(action.view.actor_id, action.source_update_id)

    navigation = NavigationController(
        publisher,
        copy.repository,
        locks,
        settings.allows_customer,
        settings.is_administrator,
        before_action=end_input,
    )
    faq = FaqController(
        FaqViews(FaqRepository(database), copy.repository),
        publisher,
        locks,
        settings.allows_customer,
    )
    screens = AdminFaqScreens(
        ManagementViews(FaqRepository(database), copy.repository),
        TreeViews(FaqRepository(database), copy.repository),
        publisher,
        settings.is_administrator,
    )
    admin = AdminFaqController(screens, DraftViews(copy.repository), edits, locks)

    async def restore_profile(origin: View, message_id: int, replacing: str) -> None:
        if origin.state.route in {STAFF_ENTRY, STAFF_ARCHIVE}:
            await accounts.restore(origin, message_id)
            return
        await restore_profile_source(users.browser, support, origin, message_id, replacing)

    async def open_profile_tickets(
        actor_id: int, telegram_id: int, parent: str, message_id: int
    ) -> None:
        await support.directory(
            Actor(actor_id, True),
            DirectoryParams(owner_id=telegram_id),
            parent=parent,
            message_id=message_id,
        )

    async def begin_restriction(action: ResolvedAction) -> None:
        await restriction_forms.begin(action)

    profiles = ProfileController(
        ProfileViews(ProfileRepository(database), SqlCopy(copy.repository), restrictions),
        publisher,
        settings.is_administrator,
        restore_profile,
        open_profile_tickets,
        begin_restriction,
    )
    restriction_forms = RestrictionForms(
        RestrictionEdits(inputs, restrictions), profiles, SqlCopy(copy.repository), locks
    )

    async def show_menu(actor_id: int, update_id: int | None) -> None:
        await presenter.menu(actor_id, update_id=update_id)

    support_feature = compose_support(
        bot,
        database,
        settings,
        publisher,
        locks,
        inputs,
        show_menu=show_menu,
        open_profile=SupportProfileEntry(SupportRepository(database), profiles).open,
        restore_external=profiles.restore,
    )
    support, worker = support_feature.browser, support_feature.worker
    users = compose_users(database, profiles, locks, inputs, panel)

    async def open_trial_settings(action: ResolvedAction, message_id: int) -> None:
        await trial_settings.from_sales(action, message_id)

    async def open_sources(action: ResolvedAction, message_id: int) -> None:
        await sources.admin.from_sales(action, message_id)

    async def open_referrals(action: ResolvedAction, message_id: int) -> None:
        await modes.open(action, message_id)

    accounts = account_ui.Accounts(
        SqlCopy(copy.repository),
        publisher,
        settings,
        profiles,
        locks,
        checkout,
        panel,
        inputs,
    )
    catalog = compose_catalog(
        database,
        publisher,
        settings,
        locks,
        inputs,
        panel,
        open_trial=open_trial_settings,
        open_sources=open_sources,
        open_referrals=open_referrals,
        checkout=checkout,
    )
    modes = ReferralModes(catalog.browser, SqlCopy(copy.repository), catalog.browser.restore)
    navigation.register(MODES, modes.act, requires_admin=True)
    early = RenewalWindow(catalog.browser)
    catalog.browser.open_window = early.open
    navigation.register(WINDOW, early.act, requires_admin=True)
    subscriptions = compose_subscriptions(
        database, copy.repository, publisher, locks, settings.allows_customer, panel
    )

    async def return_from_guide(origin: View, message_id: int) -> None:
        if origin.state.route != SUBSCRIPTIONS or origin.requires_admin:
            raise NavigationUnavailable()
        await subscriptions.show(
            origin.actor_id, SubscriptionParams.model_validate(origin.state.params), message_id
        )

    profiles.views.source = subscriptions.views.subscriptions
    wire_customer_shortcuts(accounts, subscriptions)
    subscriptions.guides = faq.guide
    faq.restore_origin = return_from_guide
    register_commerce(navigation, database, settings, panel, catalog, subscriptions)
    trials = compose_trials(
        database, panel, publisher, subscriptions, locks, settings.allows_customer
    )

    async def restore_text_origin(origin: View, message_id: int) -> None:
        await restore_text_source(
            information.admin,
            trial_settings,
            origin,
            message_id,
            extra={REMINDER_TEMPLATE_DIRECTORY: reminders.templates.restore},
        )

    async def open_reminders(action: ResolvedAction, data: str, message_id: int) -> str | None:
        return await reminders.browser.from_texts(action, data, message_id)

    texts = compose_texts(
        database,
        publisher,
        settings,
        locks,
        inputs,
        restore_origin=restore_text_origin,
        entries={"reminders": ("reminders.open", open_reminders)},
        previews=reminder_previews(database, bot),
    )
    reminders = compose_reminders(
        database,
        panel,
        ReminderContext(
            publisher,
            settings,
            inputs,
            locks,
            texts.browser.restore,
            texts.browser.open_slot,
            subscriptions,
            restrictions,
        ),
    )
    information = compose_information(
        database,
        publisher,
        settings,
        locks,
        inputs,
        public_contacts or PublicContacts(),
        texts.browser.open_slot,
    )
    trial_settings = compose_trial_settings(
        publisher,
        settings.is_administrator,
        inputs,
        locks,
        catalog,
        texts,
        panel,
    )
    menu = compose_menu(database, publisher, settings, locks, inputs, trials.available)
    presenter = Presenter(bot, copy, menu.keyboard, refresh=menu.refresh)
    direct_messages = compose_direct_messages(bot, database, settings, publisher, locks, inputs)
    profiles.direct = direct_messages.controller.from_profile
    profiles.views.direct = True
    direct_messages.controller.profiles = profiles
    sources = compose_sources(
        database, publisher, settings, locks, inputs, panel, catalog.browser.restore, source_trust
    )
    sources.register(navigation)
    proxies = compose_proxies(database, publisher, settings, locks, inputs, panel)
    broadcasts = compose_broadcasts(
        database,
        panel,
        settings,
        TextFormRuntime(
            publisher, SqlCopy(copy.repository), inputs, locks, settings.is_administrator
        ),
        restrictions,
    )
    monitoring = compose_monitoring(database, publisher, settings)

    async def open_welcome(action: ResolvedAction, _data: str, message_id: int) -> str | None:
        await texts.browser.open_slot(action.view, "welcome", message_id)
        return None

    shortcuts = instructions.Instructions(
        SqlCopy(copy.repository), publisher, settings.is_administrator
    )
    navigation.register(instructions.ROUTE, shortcuts.act, requires_admin=True)
    home = AdminHome(
        publisher,
        copy.repository,
        settings.is_administrator,
        {
            "monitoring": monitoring.from_admin,
            "faq": admin.act,
            "instructions": shortcuts.open,
            "welcome": open_welcome,
            "reminders": open_reminders,
            "support": support.from_admin,
            "sales": catalog.browser.from_admin,
            "payments": accounts.from_admin,
            "texts": texts.browser.from_admin,
            "information": information.admin.from_admin,
            "menu": menu.admin.from_admin,
            "direct_message": direct_messages.controller.from_admin,
            "broadcast": broadcasts.controller.from_admin,
            "users": users.browser.from_admin,
            "proxies": proxies.admin.from_admin,
        },
        locks,
    )
    dispatcher.startup.register(worker.start)
    dispatcher.shutdown.register(worker.stop)
    dispatcher.startup.register(menu.worker.start)
    dispatcher.shutdown.register(menu.worker.stop)
    dispatcher.startup.register(direct_messages.worker.start)
    dispatcher.shutdown.register(direct_messages.worker.stop)
    dispatcher.startup.register(broadcasts.worker.start)
    dispatcher.shutdown.register(broadcasts.worker.stop)
    sources.schedule(dispatcher)
    register_trial_history(dispatcher, database, panel)
    alerts = RefundNotices(bot, database, SqlCopy(copy.repository), settings.administrators)
    dispatcher.startup.register(alerts.start)
    dispatcher.shutdown.register(alerts.stop)
    attention = PaymentNotices(bot, database, SqlCopy(copy.repository), settings.administrators)
    dispatcher.startup.register(attention.start)
    dispatcher.shutdown.register(attention.stop)
    if panel is not None:
        corrections = Corrections(database, panel, panel.settings.key)
        dispatcher.startup.register(corrections.start)
        dispatcher.shutdown.register(corrections.stop)
        notices = AccessNotices(bot, database, SqlCopy(copy.repository), settings.allows_customer)
        dispatcher.startup.register(notices.start)
        dispatcher.shutdown.register(notices.stop)
    register_reminder_worker(dispatcher, reminders)
    tree = TreeActions(screens)
    navigation.register(FAQ_VIEW, faq.act)
    navigation.register(MONITORING_ROUTE, monitoring.act, requires_admin=True)
    navigation.register(
        HOME,
        home.act,
        requires_admin=True,
        input_actions=frozenset({"direct_message", "broadcast"}),
    )
    navigation.register(
        DIRECT_MESSAGE_FORM,
        direct_messages.controller.act,
        requires_admin=True,
        preserves_input=True,
    )
    navigation.register(
        BROADCAST_FORM, broadcasts.controller.act, requires_admin=True, preserves_input=True
    )
    menu.register(navigation)
    proxies.register(navigation)
    register_information(navigation, information)
    navigation.register(
        PROFILE, profiles.act, requires_admin=True, input_actions={"restriction", "direct_message"}
    )
    navigation.register(
        RESTRICTION_FORM, restriction_forms.act, requires_admin=True, preserves_input=True
    )
    navigation.register(
        USER_DIRECTORY, users.browser.act, requires_admin=True, input_actions=frozenset({"search"})
    )
    navigation.register(USER_SEARCH, users.search.cancel, requires_admin=True, preserves_input=True)
    listeners = local_editor.Editor(catalog.browser, trial_settings, panel)
    catalog.browser.offer_actions["locals"] = listeners.open
    trial_settings.open_locals = listeners.open
    navigation.register(local_editor.ROUTE, listeners.act, requires_admin=True)
    warp_editor = local_editor.Editor(catalog.browser, trial_settings, panel, warp=True)
    catalog.browser.offer_actions["warp"] = warp_editor.open
    trial_settings.open_warp = warp_editor.open
    navigation.register(warp_editor.route, warp_editor.act, requires_admin=True)
    labels = remark_editor.Editor(catalog.browser, trial_settings, inputs, locks, panel)
    catalog.browser.offer_actions["remark"] = labels.open
    trial_settings.open_label = labels.open
    navigation.register(
        remark_editor.ROUTE, labels.act, requires_admin=True, input_actions={"edit"}
    )
    notes = NoteEditor(subscriptions, inputs)
    subscriptions.note = notes.act
    navigation.register(SUB_NOTE, notes.act, input_actions={"delete_note"})
    navigation.register(SUBSCRIPTIONS, subscriptions.act, input_actions={"note"})
    navigation.register(TRIAL, trials.act)
    register_trial_settings(navigation, trial_settings)
    register_reminders(navigation, reminders)
    navigation.register(CATALOG_VISIBILITY, catalog.visibility.act, requires_admin=True)
    navigation.register(CATALOG_REMOVE, catalog.removal.act, requires_admin=True)
    navigation.register(CATALOG_PREVIEW, catalog.preview.act, requires_admin=True)
    navigation.register(PUBLIC_CATALOG, catalog.storefront.act)
    navigation.register(SALE_CARD, catalog.storefront.act)
    for selected in (CATALOG_SALES, CATALOG_DIRECTORY, CATALOG_OFFER):
        navigation.register(
            selected,
            catalog.browser.act,
            requires_admin=True,
            input_actions=frozenset({"new", "title", "description"}),
        )
    navigation.register(CATALOG_FORM, catalog.forms.act, requires_admin=True, preserves_input=True)
    for selected in (TEXT_DIRECTORY, TEXT_SLOT):
        navigation.register(
            selected, texts.browser.act, requires_admin=True, input_actions=frozenset({"edit"})
        )
    navigation.register(TEXT_FORM, texts.forms.act, requires_admin=True, preserves_input=True)
    navigation.register(
        GROUPS,
        catalog.groups.act,
        requires_admin=True,
        input_actions=frozenset({"group_" + str(index) for index in range(8)}),
    )
    if panel is not None:
        catalog.groups.transfers = Transfers(database, panel, panel.settings.key)
        maintenance = Maintenance(database, panel, panel.settings.key)
        dispatcher.startup.register(maintenance.start)
        dispatcher.shutdown.register(maintenance.stop)
    navigation.register(TRANSFER, catalog.groups.act, requires_admin=True)
    navigation.register(GROUP_FORM, catalog.groups.act, requires_admin=True, preserves_input=True)
    for selected in (PERIODS, PERIOD):
        navigation.register(
            selected,
            catalog.periods.browser.act,
            requires_admin=True,
            input_actions=frozenset({"new", "edit"}),
        )
    navigation.register(
        PERIOD_FORM, catalog.periods.forms.act, requires_admin=True, preserves_input=True
    )
    register_support(navigation, support_feature)
    navigation.register(
        MANAGE,
        admin.act,
        requires_admin=True,
        input_actions=frozenset({"title", "body", "url", "add_page", "add_link"}),
    )
    navigation.register(DRAFT, admin.act, requires_admin=True, preserves_input=True)
    for route in (SETTINGS, CONFIRM):
        navigation.register(route, tree.act, requires_admin=True)
    dispatcher.message.outer_middleware(menu.middleware)
    dispatcher.callback_query.outer_middleware(menu.middleware)
    dispatcher.message.outer_middleware(
        InputExitMiddleware(
            copy.repository,
            tuple("menu." + key for key in (*MENU, "admin")),
            locks,
            cancel_input,
            settings.allows_customer,
        )
    )
    dispatcher.message.outer_middleware(menu.guard)
    dispatcher.callback_query.outer_middleware(menu.guard)
    dispatcher.include_router(navigation_router(navigation))
    dispatcher.include_router(admin_router(home))
    dispatcher.include_router(account_ui.register(accounts, navigation))
    dispatcher.include_router(information_router(information.browser))
    dispatcher.include_router(proxies_router(proxies.browser))
    dispatcher.include_router(storefront_router(catalog.storefront))
    catalog.register_checkout(dispatcher, navigation)
    dispatcher.include_router(subscriptions_router(subscriptions))
    dispatcher.include_router(trials_router(trials))
    dispatcher.include_router(support_router(support))
    dispatcher.include_router(faq_router(faq))
    dispatcher.include_router(
        album_router(
            SupportAlbums(database),
            settings.allows_customer,
            settings.is_administrator,
            locks,
        )
    )
    dispatcher.include_router(
        input_router(
            inputs,
            settings.allows_customer,
            {
                SUB_NOTE: notes.capture,
                remark_editor.ROUTE: labels.capture,
                FEATURE: admin.capture,
                BROADCAST_INPUT: broadcasts.controller.capture,
                SUPPORT_INPUT: support.forms.capture,
                SUPPORT_SEARCH: support_feature.search.capture,
                CATALOG_INPUT: catalog.forms.capture,
                PERIOD_INPUT: catalog.periods.forms.capture,
                GROUP_INPUT: catalog.groups.input.capture,
                TEXT_INPUT: texts.forms.capture,
                INFORMATION_INPUT: information.forms.capture,
                DIRECT_MESSAGE_INPUT: direct_messages.controller.capture,
                USER_SEARCH_INPUT: users.search.capture,
                PAYMENT_SEARCH: accounts.search.capture,
                RECOVER: accounts.recovery.capture,
                RESTRICTION_INPUT: restriction_forms.input.capture,
                TRIAL_SETTINGS_INPUT: trial_settings.input.capture,
                REMINDER_INPUT: reminders.policy.input.capture,
                PROXY_INPUT: proxies.forms.input.capture,
                source_forms.FEATURE: sources.forms.input.capture,
            },
        )
    )
    dispatcher.include_router(router(presenter, settings))
    return dispatcher
