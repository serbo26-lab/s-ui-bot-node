"""Connect one administrative broadcast block through existing services and lifecycle."""

from dataclasses import dataclass

from sui_bot.broadcasts.audiences import BroadcastAudience
from sui_bot.broadcasts.forms import BroadcastForms
from sui_bot.broadcasts.results import BroadcastResults
from sui_bot.broadcasts.store import FEATURE, cancel_context
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.config import TelegramSettings
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.restrictions.repository import Restrictions
from sui_bot.storage.database import Database
from sui_bot.telegram.broadcasts.controller import BroadcastController
from sui_bot.telegram.broadcasts.delivery import BroadcastDeliveries
from sui_bot.telegram.broadcasts.messages import plan
from sui_bot.telegram.broadcasts.views import BroadcastViews
from sui_bot.telegram.broadcasts.worker import BroadcastWorker
from sui_bot.telegram.form_input import TextFormRuntime
from sui_bot.trials.reading import TrialReads
from sui_bot.users.access import ActiveAccessSource
from sui_bot.users.availability import KnownUsers


@dataclass(frozen=True)
class BroadcastFeature:
    controller: BroadcastController
    worker: BroadcastWorker


def compose_broadcasts(
    database: Database,
    panel: NativePanelClient | None,
    settings: TelegramSettings,
    runtime: TextFormRuntime,
    restrictions: Restrictions,
) -> BroadcastFeature:
    runtime.inputs.register(FEATURE, cancel_context)
    source = ActiveAccessSource(
        panel,
        CatalogMarkers(database),
        TrialReads(database, panel, panel.settings.key) if panel is not None else None,
    )
    audience = BroadcastAudience(source, KnownUsers(database), settings.is_administrator)

    async def allowed(actor: int) -> bool:
        return (
            settings.is_allowed_test_actor(actor) and not (await restrictions.read(actor)).blocked
        )

    delivery = BroadcastDeliveries(
        runtime.publisher.bot, database, settings.is_administrator, allowed
    )
    forms = BroadcastForms(
        runtime.inputs, audience, plan, delivery.queue, settings.is_administrator
    )
    views = BroadcastViews(runtime.copy, delivery.repository, BroadcastResults(database))
    return BroadcastFeature(
        BroadcastController(forms, views, delivery, runtime), BroadcastWorker(delivery)
    )
