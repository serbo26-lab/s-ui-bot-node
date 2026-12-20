"""Transaction-local catalog mutations shared by repositories and admin forms."""

from datetime import datetime

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.catalog.models import (
    MIN_PRICE_MINOR,
    CatalogConflict,
    CatalogKey,
    CatalogUnavailable,
    LastAvailablePeriod,
    OfferMetadata,
    PeriodTerms,
    SaleState,
    require_price,
)
from sui_bot.content.codec import encode_entities
from sui_bot.identifiers import positive
from sui_bot.storage.timestamps import to_timestamp

KEY = TypeAdapter(CatalogKey)


async def require_offer(connection: aiosqlite.Connection, key: str) -> aiosqlite.Row:
    async with connection.execute("SELECT * FROM catalog_offers WHERE key=?", (key,)) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise CatalogUnavailable()
    return row


async def require_draft(connection: aiosqlite.Connection, key: str) -> aiosqlite.Row:
    row = await require_offer(connection, key)
    if row["state"] != SaleState.DRAFT:
        raise CatalogUnavailable()
    return row


async def touch(
    connection: aiosqlite.Connection, key: str, expected_revision: int, timestamp: int
) -> SaleState:
    positive(expected_revision)
    await require_offer(connection, key)
    async with connection.execute(
        "UPDATE catalog_offers SET revision=revision+1,updated_at=MAX(updated_at,?) "
        "WHERE key=? AND revision=? RETURNING state",
        (timestamp, key, expected_revision),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise CatalogConflict()
    return SaleState(row["state"])


async def create(
    connection: aiosqlite.Connection, key: str, metadata: OfferMetadata, *, now: datetime
) -> None:
    identifier, timestamp = KEY.validate_python(key), to_timestamp(now)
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


async def edit_metadata(
    connection: aiosqlite.Connection,
    key: str,
    metadata: OfferMetadata,
    *,
    expected_revision: int,
    now: datetime,
) -> None:
    identifier, timestamp = KEY.validate_python(key), to_timestamp(now)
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
    connection: aiosqlite.Connection,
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
    require_price(terms.price_minor)
    if type(enabled) is not bool:
        raise ValueError("An explicit period availability flag is required")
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
    connection: aiosqlite.Connection,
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
    require_price(terms.price_minor)
    if type(enabled) is not bool:
        raise ValueError("An explicit period availability flag is required")
    state = await touch(connection, identifier, expected_revision, timestamp)
    if not enabled and state != SaleState.DRAFT:
        await require_renewable_period(connection, identifier, period)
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


async def require_renewable_period(
    connection: aiosqlite.Connection, offer_key: str, period_key: str
) -> None:
    async with connection.execute(
        "SELECT key FROM catalog_periods WHERE offer_key=? AND enabled=1 "
        "AND price_minor>=? LIMIT 2",
        (offer_key, MIN_PRICE_MINOR),
    ) as cursor:
        active = list(await cursor.fetchall())
    if len(active) == 1 and active[0]["key"] == period_key:
        raise LastAvailablePeriod()
