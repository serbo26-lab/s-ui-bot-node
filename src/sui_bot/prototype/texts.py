"""Compose registered text editing with explicit input, source and rendering services."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sui_bot.config import TelegramSettings
from sui_bot.content.editing.interaction import TextEdits
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.texts.controller import TextController
from sui_bot.telegram.texts.form_views import TextFormViews
from sui_bot.telegram.texts.forms import TextForms
from sui_bot.telegram.texts.views import TextViews


@dataclass(frozen=True)
class TextFeature:
    browser: TextController
    forms: TextForms


def compose_texts(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    *,
    restore_origin: Callable[[View, int], Awaitable[None]] | None = None,
) -> TextFeature:
    content = ContentRepository(database)
    views = TextViews(publisher.bot, content, SqlCopy(content))

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    browser = TextController(
        views, publisher, settings.is_administrator, begin, restore_origin=restore_origin
    )
    forms = TextForms(TextEdits(inputs), TextFormViews(views), browser, locks)
    return TextFeature(browser, forms)
