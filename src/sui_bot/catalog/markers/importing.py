"""Import commercial labels for existing access; no prices, sales or panel writes."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from sui_bot.catalog import draft_store, entries
from sui_bot.catalog.markers.models import Marker
from sui_bot.catalog.markers.repository import add
from sui_bot.catalog.models import CatalogConflict, CatalogKey, OfferMetadata, Value
from sui_bot.storage.database import Database

MAX_SOURCE_BYTES = 1024 * 1024


class SourceOffer(Value):
    key: CatalogKey
    title: str
    aliases: tuple[Marker, ...] = Field(default=(), max_length=100)

    @model_validator(mode="after")
    def commercial_label(self) -> SourceOffer:
        if self.key in {"test", "trial"}:
            raise ValueError("Old trial entries must be excluded from this commercial source")
        OfferMetadata(title=self.title)
        return self

    def markers(self, server_code: str) -> tuple[str, ...]:
        return tuple(dict.fromkeys((self.key, f"{self.key}_{server_code}", *self.aliases)))


class MarkerSource(Value):
    format_version: Literal[1]
    server_code: Marker
    offers: tuple[SourceOffer, ...] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def unambiguous(self) -> MarkerSource:
        if len({offer.key for offer in self.offers}) != len(self.offers):
            raise ValueError("The source contains duplicate commercial keys")
        owners: dict[str, str] = {}
        for offer in self.offers:
            for marker in offer.markers(self.server_code):
                previous = owners.setdefault(marker, offer.key)
                if previous != offer.key:
                    raise ValueError("The source has an ambiguous PLAN alias")
        return self

    @classmethod
    def read(cls, path: Path, *, directory: Path) -> MarkerSource:
        root = directory.resolve(strict=True)
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError("The commercial marker source is outside the trusted directory")
        with resolved.open("rb") as stream:
            value = stream.read(MAX_SOURCE_BYTES + 1)
        if len(value) > MAX_SOURCE_BYTES:
            raise ValueError("The commercial marker source exceeds the size limit")
        return cls.model_validate_json(value)


@dataclass(frozen=True)
class ImportCounts:
    created: int
    existing: int


async def import_markers(
    database: Database, source: MarkerSource, *, now: datetime
) -> ImportCounts:
    """All-or-nothing labels and aliases, preserving every existing commercial setting."""
    created = 0
    async with database.transaction() as connection:
        for offer in source.offers:
            async with connection.execute(
                "SELECT 1 FROM catalog_offers WHERE key=?", (offer.key,)
            ) as cursor:
                exists = await cursor.fetchone() is not None
            if exists:
                known = await entries.load(connection, offer.key)
                if known.metadata.title != offer.title:
                    raise CatalogConflict()
            else:
                await draft_store.create(
                    connection, offer.key, OfferMetadata(title=offer.title), now=now
                )
                created += 1
            for marker in offer.markers(source.server_code):
                await add(connection, marker, offer.key)
    return ImportCounts(created, len(source.offers) - created)
