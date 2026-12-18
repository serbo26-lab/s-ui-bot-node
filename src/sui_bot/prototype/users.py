"""Connect known-user browsing without inventing an unavailable new-trial source."""

from dataclasses import dataclass

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.profiles.controller import ProfileController
from sui_bot.telegram.users.controller import UserController
from sui_bot.telegram.users.params import FEATURE
from sui_bot.telegram.users.search import UserSearch
from sui_bot.telegram.users.views import UserViews
from sui_bot.trials.reading import TrialReads
from sui_bot.users.directory import UserDirectory
from sui_bot.users.repository import CustomerRepository


@dataclass(frozen=True)
class UserFeature:
    browser: UserController
    search: UserSearch


def compose_users(
    database: Database,
    profiles: ProfileController,
    locks: ActorLocks,
    inputs: InputCoordinator,
    panel: NativePanelClient | None,
) -> UserFeature:
    inputs.register(FEATURE)
    copy = SqlCopy(ContentRepository(database))

    async def begin(action: ResolvedAction) -> None:
        await search.begin(action)

    browser = UserController(
        UserViews(
            copy,
            UserDirectory(
                CustomerRepository(database),
                panel,
                CatalogMarkers(database),
                TrialReads(database, panel, panel.settings.key) if panel is not None else None,
            ),
        ),
        profiles,
        begin,
    )
    search = UserSearch(
        browser, TextFormRuntime(profiles.publisher, copy, inputs, locks, profiles.administrator)
    )
    return UserFeature(browser, search)
