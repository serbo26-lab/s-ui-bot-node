"""Compose the period adapter with explicit catalog restoration and shared input services."""

from dataclasses import dataclass

from sui_bot.catalog.periods.interaction import PeriodEdits
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ResolvedAction
from sui_bot.storage.database import Database
from sui_bot.telegram.catalog.controller import CatalogController
from sui_bot.telegram.catalog.period_controller import PeriodController
from sui_bot.telegram.catalog.period_form_views import PeriodFormViews
from sui_bot.telegram.catalog.period_forms import PeriodForms
from sui_bot.telegram.catalog.period_views import PeriodViews
from sui_bot.telegram.locks import ActorLocks


@dataclass(frozen=True)
class PeriodFeature:
    browser: PeriodController
    forms: PeriodForms


def compose_periods(
    database: Database, catalog: CatalogController, locks: ActorLocks, inputs: InputCoordinator
) -> PeriodFeature:
    queries = PeriodQueries(database)
    views = PeriodViews(queries, catalog.views)

    async def begin(action: ResolvedAction) -> None:
        await forms.begin(action)

    browser = PeriodController(views, catalog, begin)
    forms = PeriodForms(
        PeriodEdits(inputs), PeriodFormViews(catalog.views, queries), browser, locks
    )
    return PeriodFeature(browser, forms)
