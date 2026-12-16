"""Compose registered text editing with explicit input, source and rendering services."""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from sui_bot.config import TelegramSettings
from sui_bot.content.editing.interaction import TextEdits
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.information.admin import InformationAdmin
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import ActionHandler
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.templates import TemplatePreview
from sui_bot.telegram.texts.controller import TextController
from sui_bot.telegram.texts.form_views import TextFormViews
from sui_bot.telegram.texts.forms import TextForms
from sui_bot.telegram.texts.views import TextViews
from sui_bot.telegram.trials.settings_controller import TrialSettingsController
from sui_bot.telegram.trials.settings_views import SETTINGS as TRIAL_SETTINGS


@dataclass(frozen=True)
class TextFeature:
    browser: TextController
    forms: TextForms


async def restore_text_source(
    information: InformationAdmin,
    trials: TrialSettingsController,
    origin: View,
    message_id: int,
    *,
    extra: Mapping[str, Callable[[View, int], Awaitable[None]]] | None = None,
) -> None:
    restorers = {TRIAL_SETTINGS: trials.restore, **dict(extra or {})}
    await restorers.get(origin.state.route, information.restore)(origin, message_id)


def compose_texts(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    *,
    restore_origin: Callable[[View, int], Awaitable[None]] | None = None,
    entries: Mapping[str, tuple[str, ActionHandler]] | None = None,
    previews: Mapping[str, TemplatePreview] | None = None,
) -> TextFeature:
    content = ContentRepository(database)
    extra = dict(entries or {})
    views = TextViews(
        publisher.bot,
        content,
        SqlCopy(content),
        entries={name: value[0] for name, value in extra.items()},
        previews=previews,
    )

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    browser = TextController(
        views,
        publisher,
        settings.is_administrator,
        begin,
        restore_origin=restore_origin,
        entries={name: value[1] for name, value in extra.items()},
    )
    forms = TextForms(TextEdits(inputs), TextFormViews(views), browser, locks)
    return TextFeature(browser, forms)
