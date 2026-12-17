"""Build the catalog with shared commercial projections and native group reads."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from aiogram import Dispatcher

from sui_bot.catalog.binding.directory import GroupDirectory
from sui_bot.catalog.binding.interaction import GroupBindings
from sui_bot.catalog.editing.interaction import CatalogEdits
from sui_bot.catalog.preview import OfferPreviews
from sui_bot.catalog.publication.service import CatalogVisibility
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.catalog.removal import CatalogRemoval
from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction
from sui_bot.prototype.catalog_periods import PeriodFeature, compose_periods
from sui_bot.storage.database import Database
from sui_bot.telegram.catalog.checkout import CheckoutController, CheckoutServices
from sui_bot.telegram.catalog.checkout import router as checkout_router
from sui_bot.telegram.catalog.checkout_views import PAYMENT, REVIEW
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.form_views import FormViews
from sui_bot.telegram.catalog.forms import CatalogForms
from sui_bot.telegram.catalog.groups.controller import GroupController
from sui_bot.telegram.catalog.groups.views import GroupViews
from sui_bot.telegram.catalog.preview import PreviewViews
from sui_bot.telegram.catalog.preview_controller import PreviewController
from sui_bot.telegram.catalog.public import PublicCatalog
from sui_bot.telegram.catalog.removal import RemovalController
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.catalog.visibility_controller import VisibilityController
from sui_bot.telegram.catalog.visibility_views import VisibilityViews
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher


@dataclass(frozen=True)
class CatalogFeature:
    browser: CatalogController
    forms: CatalogForms
    periods: PeriodFeature
    groups: GroupController
    visibility: VisibilityController
    removal: RemovalController
    preview: PreviewController
    storefront: PublicCatalog
    checkout: CheckoutController | None

    def register_checkout(self, dispatcher: Dispatcher, navigation: NavigationController) -> None:
        if self.checkout is None:
            return
        navigation.register(REVIEW, self.checkout.act)
        navigation.register(PAYMENT, self.checkout.act)
        dispatcher.include_router(checkout_router(self.checkout))


def compose_catalog(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    panel: NativePanelClient | None = None,
    *,
    open_trial: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
    open_sources: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
    open_referrals: Callable[[ResolvedAction, int], Awaitable[None]] | None = None,
    checkout: CheckoutServices | None = None,
) -> CatalogFeature:
    views = CatalogViews(CatalogQueries(database), SqlCopy(ContentRepository(database)))
    panel_key = panel.settings.key if panel is not None else None

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    async def open_periods(action: ResolvedAction, message_id: int) -> None:
        await periods.browser.from_offer(action, message_id)

    async def open_groups(action: ResolvedAction, message_id: int) -> None:
        await groups.from_offer(action, message_id)

    async def open_visibility(action: ResolvedAction, message_id: int) -> str | None:
        return await visibility.from_offer(action, message_id)

    async def open_removal(action: ResolvedAction, message_id: int) -> str | None:
        return await removal.from_card(action, message_id)

    async def open_preview(action: ResolvedAction, message_id: int) -> str | None:
        return await preview.open(action, message_id)

    browser = CatalogController(
        views,
        publisher,
        settings.is_administrator,
        begin,
        open_periods,
        open_groups,
        open_trial=open_trial,
        open_sources=open_sources,
        open_referrals=open_referrals,
        open_visibility=open_visibility,
        open_removal=open_removal,
        open_preview=open_preview,
    )
    forms = CatalogForms(CatalogEdits(inputs), FormViews(views), browser, locks)
    periods = compose_periods(database, browser, locks, inputs)
    bindings = GroupBindings(inputs, panel, panel_key)
    directory = GroupDirectory(panel, panel_key) if panel is not None and panel_key else None
    groups = GroupController(GroupViews(views, bindings, directory), bindings, browser, locks)
    visibility = VisibilityController(
        VisibilityViews(views, groups.views), CatalogVisibility(database, panel, panel_key), browser
    )
    removal = RemovalController(
        CatalogRemoval(database, panel, panel_key), browser, periods.browser
    )
    previews = PreviewViews(OfferPreviews(database, panel, panel_key), views.copy)
    preview = PreviewController(previews, publisher, settings.is_administrator, browser.restore)
    customer_checkout = (
        CheckoutController(checkout, previews, publisher, settings.is_allowed_test_actor, locks)
        if checkout is not None
        else None
    )
    storefront = PublicCatalog(
        views.queries, previews, publisher, settings.is_allowed_test_actor, locks, customer_checkout
    )
    return CatalogFeature(
        browser, forms, periods, groups, visibility, removal, preview, storefront, customer_checkout
    )
