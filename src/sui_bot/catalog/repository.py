"""Transactional hidden drafts only; no publication, deletion or panel side effects."""

from datetime import datetime

from sui_bot.catalog import draft_store
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.models import (
    Draft,
    OfferMetadata,
    PeriodTerms,
)
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp


class CatalogDrafts:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def create(self, key: str, metadata: OfferMetadata, *, now: datetime) -> None:
        async with self.database.transaction() as connection:
            await draft_store.create(connection, key, metadata, now=now)

    async def get(self, key: str) -> Draft:
        identifier = draft_store.KEY.validate_python(key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            row = await draft_store.require_draft(connection, identifier)
            async with connection.execute(
                "SELECT * FROM catalog_periods WHERE offer_key=? ORDER BY position,key",
                (identifier,),
            ) as cursor:
                periods = tuple(catalog_rows.period(item) for item in await cursor.fetchall())
        return Draft(
            identifier,
            catalog_rows.metadata(row),
            row["revision"],
            row["position"],
            periods,
            from_timestamp(row["created_at"]),
            from_timestamp(row["updated_at"]),
        )

    async def edit_metadata(
        self, key: str, metadata: OfferMetadata, *, expected_revision: int, now: datetime
    ) -> None:
        async with self.database.transaction() as connection:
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
            await draft_store.edit_period(
                connection,
                key,
                period_key,
                terms,
                expected_revision=expected_revision,
                now=now,
                enabled=enabled,
            )
