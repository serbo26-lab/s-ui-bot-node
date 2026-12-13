"""Transactional hidden drafts only; no publication, deletion or panel side effects."""

from datetime import datetime

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.catalog.models import (
    CatalogConflict,
    CatalogKey,
    CatalogUnavailable,
    Draft,
    OfferMetadata,
    Period,
    PeriodTerms,
)
from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.identifiers import positive
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

KEY = TypeAdapter(CatalogKey)


def period_from_row(row: aiosqlite.Row) -> Period:
    return Period(
        row["key"],
        PeriodTerms(
            days=row["days"],
            price_minor=row["price_minor"],
            currency=row["currency"],
            scale=row["scale"],
            quota_bytes=row["quota_bytes"],
            auto_reset=bool(row["auto_reset"]),
            reset_days=row["reset_days"],
        ),
        bool(row["enabled"]),
        row["position"],
        row["revision"],
    )


async def require_draft(connection: aiosqlite.Connection, key: str) -> aiosqlite.Row:
    async with connection.execute("SELECT * FROM catalog_offers WHERE key=?", (key,)) as cursor:
        row = await cursor.fetchone()
    if row is None or row["state"] != "draft":
        raise CatalogUnavailable()
    return row


async def touch(
    connection: aiosqlite.Connection, key: str, expected_revision: int, timestamp: int
) -> None:
    positive(expected_revision)
    await require_draft(connection, key)
    cursor = await connection.execute(
        "UPDATE catalog_offers SET revision=revision+1,updated_at=MAX(updated_at,?) "
        "WHERE key=? AND state='draft' AND revision=?",
        (timestamp, key, expected_revision),
    )
    if cursor.rowcount != 1:
        raise CatalogConflict()


class CatalogDrafts:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def create(self, key: str, metadata: OfferMetadata, *, now: datetime) -> None:
        identifier, timestamp = KEY.validate_python(key), to_timestamp(now)
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT 1 FROM catalog_offers WHERE key=?", (identifier,)
            ) as cursor:
                if await cursor.fetchone() is not None:
                    raise CatalogConflict()
            await connection.execute(
                "INSERT INTO catalog_offers(key,title,description,entities_json,position,"
                "created_at,updated_at) SELECT ?,?,?,?,COALESCE(MAX(position)+1,0),?,? "
                "FROM catalog_offers",
                (
                    identifier,
                    metadata.title,
                    metadata.description.text,
                    encode_entities(metadata.description),
                    timestamp,
                    timestamp,
                ),
            )

    async def get(self, key: str) -> Draft:
        identifier = KEY.validate_python(key)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            row = await require_draft(connection, identifier)
            async with connection.execute(
                "SELECT * FROM catalog_periods WHERE offer_key=? ORDER BY position,key",
                (identifier,),
            ) as cursor:
                periods = tuple(period_from_row(item) for item in await cursor.fetchall())
        return Draft(
            identifier,
            OfferMetadata(
                title=row["title"],
                description=decode_text(row["description"], row["entities_json"]),
            ),
            row["revision"],
            row["position"],
            periods,
            from_timestamp(row["created_at"]),
            from_timestamp(row["updated_at"]),
        )

    async def edit_metadata(
        self, key: str, metadata: OfferMetadata, *, expected_revision: int, now: datetime
    ) -> None:
        identifier, timestamp = KEY.validate_python(key), to_timestamp(now)
        async with self.database.transaction() as connection:
            await touch(connection, identifier, expected_revision, timestamp)
            await connection.execute(
                "UPDATE catalog_offers SET title=?,description=?,entities_json=? WHERE key=?",
                (
                    metadata.title,
                    metadata.description.text,
                    encode_entities(metadata.description),
                    identifier,
                ),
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
        identifier, period = KEY.validate_python(key), KEY.validate_python(period_key)
        timestamp = to_timestamp(now)
        if type(enabled) is not bool:
            raise ValueError("An explicit period availability flag is required")
        async with self.database.transaction() as connection:
            await touch(connection, identifier, expected_revision, timestamp)
            async with connection.execute(
                "SELECT 1 FROM catalog_periods WHERE offer_key=? AND key=?", (identifier, period)
            ) as cursor:
                if await cursor.fetchone() is not None:
                    raise CatalogConflict()
            await connection.execute(
                "INSERT INTO catalog_periods(offer_key,key,days,price_minor,quota_bytes,"
                "auto_reset,reset_days,enabled,position) "
                "SELECT ?,?,?,?,?,?,?,?,COALESCE(MAX(position)+1,0) FROM catalog_periods "
                "WHERE offer_key=?",
                (
                    identifier,
                    period,
                    terms.days,
                    terms.price_minor,
                    terms.quota_bytes,
                    terms.auto_reset,
                    terms.reset_days,
                    enabled,
                    identifier,
                ),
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
        identifier, period = KEY.validate_python(key), KEY.validate_python(period_key)
        timestamp = to_timestamp(now)
        if type(enabled) is not bool:
            raise ValueError("An explicit period availability flag is required")
        async with self.database.transaction() as connection:
            await touch(connection, identifier, expected_revision, timestamp)
            cursor = await connection.execute(
                "UPDATE catalog_periods SET days=?,price_minor=?,quota_bytes=?,auto_reset=?,"
                "reset_days=?,enabled=?,revision=revision+1 WHERE offer_key=? AND key=?",
                (
                    terms.days,
                    terms.price_minor,
                    terms.quota_bytes,
                    terms.auto_reset,
                    terms.reset_days,
                    enabled,
                    identifier,
                    period,
                ),
            )
            if cursor.rowcount != 1:
                raise CatalogUnavailable()
