"""Read a bounded commercial preview and current native group facts."""

from dataclasses import dataclass

from pydantic import ValidationError

from sui_bot.catalog import entries, rows
from sui_bot.catalog.binding import store as bindings
from sui_bot.catalog.binding.models import GroupBinding, GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import verified_group
from sui_bot.catalog.models import (
    MIN_PRICE_MINOR,
    CatalogConflict,
    CatalogUnavailable,
    OfferMetadata,
    Period,
    SaleState,
)
from sui_bot.features import store as features
from sui_bot.features.models import Feature
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.storage.database import Database

PERIODS_PER_PAGE = 5


@dataclass(frozen=True)
class PreviewPage:
    metadata: OfferMetadata
    revision: int
    binding: GroupBinding | None
    periods: tuple[Period, ...]
    index: int
    pages: int


@dataclass(frozen=True)
class OfferPreview:
    page: PreviewPage
    group: NativeGroupFacts | None


class OfferPreviews:
    def __init__(
        self, database: Database, reader: GroupReader | None, panel_key: str | None
    ) -> None:
        self.database, self.reader, self.panel_key = database, reader, panel_key

    async def read(self, key: str, index: int, *, sale_only: bool = False) -> OfferPreview:
        page = await self._page(key, index, sale_only=sale_only)
        group = await self._group(page.binding)
        if page.binding is not None and await self._page(key, index, sale_only=sale_only) != page:
            raise CatalogConflict()
        return OfferPreview(page, group)

    async def _group(self, binding: GroupBinding | None) -> NativeGroupFacts | None:
        if binding is None or binding.panel_key != self.panel_key:
            return None
        try:
            return await verified_group(
                self.reader,
                self.panel_key,
                binding.group_name,
                self.database,
                "plan:" + binding.offer_key,
            )
        except PanelError, GroupUnavailable, ValidationError:
            return None

    async def _page(self, key: str, index: int, *, sale_only: bool) -> PreviewPage:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            row = await entries.require(
                connection, key, state=SaleState.PUBLISHED if sale_only else None
            )
            binding = await bindings.binding(connection, key)
            if sale_only and (
                binding is None
                or binding.panel_key != self.panel_key
                or not (await features.snapshot(connection)).enabled(Feature.CATALOG)
            ):
                raise CatalogUnavailable()
            async with connection.execute(
                "SELECT COUNT(*) FROM catalog_periods WHERE offer_key=? AND enabled=1 "
                "AND price_minor>=?",
                (key, MIN_PRICE_MINOR),
            ) as cursor:
                count = await cursor.fetchone()
            if count is None:
                raise RuntimeError("Enabled period count is unavailable")
            if sale_only and not count[0]:
                raise CatalogUnavailable()
            pages = max(1, (count[0] + PERIODS_PER_PAGE - 1) // PERIODS_PER_PAGE)
            selected = min(index, pages - 1)
            async with connection.execute(
                "SELECT * FROM catalog_periods WHERE offer_key=? AND enabled=1 "
                "AND price_minor>=? "
                "ORDER BY position,key LIMIT ? OFFSET ?",
                (key, MIN_PRICE_MINOR, PERIODS_PER_PAGE, selected * PERIODS_PER_PAGE),
            ) as cursor:
                periods = tuple(rows.period(period) for period in await cursor.fetchall())
        return PreviewPage(rows.metadata(row), row["revision"], binding, periods, selected, pages)
