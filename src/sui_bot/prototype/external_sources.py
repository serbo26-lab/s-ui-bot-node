"""Compose the administrator-only source catalog and bounded refresh."""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from aiogram import Dispatcher

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.config import TelegramSettings
from sui_bot.content.repository import ContentRepository
from sui_bot.external_sources.application import ApplySources
from sui_bot.external_sources.checks import check
from sui_bot.external_sources.editing import SourceEdits
from sui_bot.external_sources.impact import AudienceReads
from sui_bot.external_sources.refresh import RefreshBatch, refresh_due
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.navigation.models import ResolvedAction, View
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.external_sources.admin import COMMANDS, SourceAdmin
from sui_bot.telegram.external_sources.forms import SourceForms
from sui_bot.telegram.external_sources.params import DETAIL, DIRECTORY, FORM
from sui_bot.telegram.external_sources.views import SourceViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.trials.reading import TrialReads


@dataclass(frozen=True)
class SourceFeature:
    admin: SourceAdmin
    forms: SourceForms
    trust: SourceTrust
    application: ApplySources | None = None

    async def refresh(self) -> RefreshBatch:
        return await refresh_due(
            self.admin.views.catalog, clock=lambda: datetime.now(UTC), download=self.trust.download
        )

    def schedule(self, dispatcher: Dispatcher) -> None:
        async def scan() -> None:
            await self.refresh()

        worker = PeriodicWorker(
            scan, name="source-refresh", interval=60, logger=logging.getLogger(__name__)
        )
        dispatcher.startup.register(worker.start)
        dispatcher.shutdown.register(worker.stop)
        if self.application is not None:
            dispatcher.startup.register(self.application.start)
            dispatcher.shutdown.register(self.application.stop)

    def register(self, navigation: NavigationController) -> None:
        for route in (DIRECTORY, DETAIL):
            navigation.register(
                route,
                self.admin.act,
                requires_admin=True,
                input_actions=COMMANDS,
                acknowledge_early={"check", "enabled", "remove"},
            )
        navigation.register(
            FORM,
            self.forms.act,
            requires_admin=True,
            preserves_input=True,
            acknowledge_early={"review", "refresh"},
        )


def compose_sources(
    database: Database,
    publisher: ScreenPublisher,
    settings: TelegramSettings,
    locks: ActorLocks,
    inputs: InputCoordinator,
    panel: NativePanelClient | None,
    restore_parent: Callable[[View, int], Awaitable[None]],
    source_trust: SourceTrust | None = None,
) -> SourceFeature:
    catalog, copy = SourceCatalog(database), SqlCopy(ContentRepository(database))
    trust = source_trust or SourceTrust()
    validator = trust.validator(getattr(panel, "check_external_subscription", None))
    audience = AudienceReads(
        panel,
        CatalogMarkers(database),
        TrialReads(database, panel, panel.settings.key) if panel else None,
    )
    application = (
        ApplySources(database, panel, catalog, trust=trust)
        if panel is not None and getattr(panel.settings, "conditional_client_writes", False)
        else None
    )

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    async def check_source(identifier: int) -> None:
        await check(
            catalog,
            identifier,
            clock=lambda: datetime.now(UTC),
            download=trust.download,
            validate_subscription=validator,
        )

    admin = SourceAdmin(
        SourceViews(catalog, copy, audience, apply=application is not None),
        publisher,
        settings.is_administrator,
        begin,
        check_source,
        restore_parent,
    )
    forms = SourceForms(
        SourceEdits(
            inputs,
            settings.is_administrator,
            download=trust.download,
            validate_subscription=validator,
        ),
        admin,
        locks,
    )
    return SourceFeature(admin, forms, trust, application)
