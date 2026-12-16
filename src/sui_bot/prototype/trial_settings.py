"""Compose the confirmed settings editor without issuing or modifying native access."""

from collections.abc import Callable

from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.prototype.catalog import CatalogFeature
from sui_bot.prototype.texts import TextFeature
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.trials.basis_views import TrialBasisViews
from sui_bot.telegram.trials.settings_controller import TrialSettingsController
from sui_bot.telegram.trials.settings_views import TrialSettingsViews
from sui_bot.trials.settings_editing import TrialSettingsEdits


def compose_trial_settings(
    publisher: ScreenPublisher,
    administrator: Callable[[int], bool],
    inputs: InputCoordinator,
    locks: ActorLocks,
    catalog: CatalogFeature,
    texts: TextFeature,
    panel: NativePanelClient | None,
) -> TrialSettingsController:
    edits = TrialSettingsEdits(inputs, administrator)
    views = TrialSettingsViews(SqlCopy(ContentRepository(inputs.database)), edits)
    return TrialSettingsController(
        views,
        publisher,
        administrator,
        locks,
        catalog.browser.restore,
        texts.browser.open_slot,
        TrialBasisViews(
            inputs.database,
            views.copy,
            panel,
            panel.settings.key if panel else None,
            catalog.groups.views.facts,
        ),
    )
