"""Assemble information browsing and shared confirmed metadata input without I/O."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.information.contacts import PublicContacts
from sui_bot.information.editing.interaction import LinkEdits
from sui_bot.information.repository import InformationRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.information.admin import InformationAdmin
from sui_bot.telegram.information.controller import InformationController
from sui_bot.telegram.information.link_forms import LinkForms
from sui_bot.telegram.information.link_views import LinkViews
from sui_bot.telegram.information.links import LinkController
from sui_bot.telegram.information.views import InformationViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher


@dataclass(frozen=True)
class InformationFeature:
    browser: InformationController
    admin: InformationAdmin
    links: LinkController
    forms: LinkForms
    repository: InformationRepository


def compose_information(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    contacts: PublicContacts,
    open_text: Callable[[View, str, int], Awaitable[None]],
) -> InformationFeature:
    repository = InformationRepository(database)
    copy = SqlCopy(ContentRepository(database))
    views = InformationViews(publisher.bot, repository, copy, contacts)
    browser = InformationController(views, publisher, locks, settings.is_allowed_test_actor)

    async def open_links(origin: View, message_id: int) -> None:
        await links.open(origin, message_id)

    admin = InformationAdmin(views, publisher, settings.is_administrator, open_text, open_links)

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    links = LinkController(
        LinkViews(repository, copy), publisher, settings.is_administrator, begin, admin.restore
    )
    forms = LinkForms(LinkEdits(inputs), links, locks)
    return InformationFeature(browser, admin, links, forms, repository)
