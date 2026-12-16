"""Assemble metadata administration and native-rights browsing without remote writes."""

from dataclasses import dataclass

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.proxies.admin import COMMANDS, ProxyAdmin
from sui_bot.telegram.proxies.forms import ProxyForms
from sui_bot.telegram.proxies.params import DETAIL, DIRECTORY, FORM, PUBLIC
from sui_bot.telegram.proxies.public import PublicProxies
from sui_bot.telegram.proxies.views import ProxyViews
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram_proxies.access import ProxyRights
from sui_bot.telegram_proxies.editing import ProxyEdits
from sui_bot.telegram_proxies.models import Audience, Mode
from sui_bot.telegram_proxies.reading import CustomerProxies
from sui_bot.telegram_proxies.repository import ProxyCatalog
from sui_bot.trials.reading import TrialReads


@dataclass(frozen=True)
class ProxyFeature:
    browser: PublicProxies
    admin: ProxyAdmin
    forms: ProxyForms

    def register(self, navigation: NavigationController) -> None:
        navigation.register(PUBLIC, self.browser.act)
        commands = (
            COMMANDS
            | {"mode_" + value for value in Mode}
            | {"audience_" + value for value in Audience}
        )
        for route in (DIRECTORY, DETAIL):
            navigation.register(route, self.admin.act, requires_admin=True, input_actions=commands)
        navigation.register(FORM, self.forms.act, requires_admin=True, preserves_input=True)


def compose_proxies(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    panel: NativePanelClient | None,
) -> ProxyFeature:
    catalog, copy = ProxyCatalog(database), SqlCopy(ContentRepository(database))
    rights = ProxyRights(
        panel,
        CatalogMarkers(database),
        TrialReads(database, panel, panel.settings.key) if panel else None,
    )
    browser = PublicProxies(
        CustomerProxies(catalog, rights), copy, publisher, settings.is_allowed_test_actor, locks
    )

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    admin = ProxyAdmin(ProxyViews(catalog, copy), publisher, settings.is_administrator, begin)
    forms = ProxyForms(ProxyEdits(inputs, settings.is_administrator), admin, locks)
    return ProxyFeature(browser, admin, forms)
