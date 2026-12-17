"""Transactional hidden drafts only; no publication, deletion or panel side effects."""

from datetime import datetime

from sui_bot.catalog import draft_store, entries
from sui_bot.catalog.models import (
    Offer,
    OfferMetadata,
    PeriodTerms,
    SaleState,
)
from sui_bot.storage.database import Database


class CatalogDrafts:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def create(self, key: str, metadata: OfferMetadata, *, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await draft_store.create(connection, key, metadata, now=now)

    async def get(self, key: str) -> Offer:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            return await entries.load(connection, key, state=SaleState.DRAFT)

    async def edit_metadata(
        self, key: str, metadata: OfferMetadata, *, expected_revision: int, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
            await draft_store.require_draft(connection, key)
            await draft_store.edit_metadata(
                connection, key, metadata, expected_revision=expected_revision, now=now
            )

    async def add_period(
        self,
        key: str,
        period_key: str,
        terms: PeriodTerms,
        *,
        expected_revision: int,
        now: datetime,
        enabled: bool = True,
    ) -> None:
        async with self.database.transaction() as connection:
            await draft_store.require_draft(connection, key)
            await draft_store.add_period(
                connection,
                key,
                period_key,
                terms,
                expected_revision=expected_revision,
                now=now,
                enabled=enabled,
            )

    async def edit_period(
        self,
        key: str,
        period_key: str,
        terms: PeriodTerms,
        *,
        expected_revision: int,
        now: datetime,
        enabled: bool,
    ) -> None:
        async with self.database.transaction() as connection:
            await draft_store.require_draft(connection, key)
            await draft_store.edit_period(
                connection,
                key,
                period_key,
                terms,
                expected_revision=expected_revision,
                now=now,
                enabled=enabled,
            )
