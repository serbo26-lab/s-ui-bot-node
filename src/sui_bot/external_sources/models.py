"""The external source catalog owns metadata and assignment, never native identity."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from sui_bot.catalog.models import CatalogKey
from sui_bot.external_sources.parsing import MAX_LINKS
from sui_bot.external_sources.uris import connection_uri
from sui_bot.external_sources.urls import MAX_URI, feed_url

MAX_SOURCES = 64
MAX_ASSIGNED_LINKS = 2000
MAX_ASSIGNED_BYTES = 1024 * 1024


def source_name(value: str) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= 60
        or not value.strip()
        or any(ord(char) < 32 or 127 <= ord(char) <= 159 for char in value)
    ):
        raise ValueError("A source needs a nonempty single-line name within 60 characters")
    return value


class SourceUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The external source or catalog is unavailable")


class SourceConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The external source catalog changed; review its current revision")


class SourceCapacity(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The external source catalog or an assignment exceeds its capacity")


class Kind(StrEnum):
    TEXT = "text"
    URL = "url"


class Delivery(StrEnum):
    LINKS = "links"
    SUB = "sub"


class LinkKind(StrEnum):
    EXTERNAL = "external"
    SUB = "sub"


class Value(BaseModel):
    model_config = ConfigDict(
        frozen=True, extra="forbid", hide_input_in_errors=True, revalidate_instances="always"
    )


class Link(Value):
    type: LinkKind
    uri: str = Field(strict=True, min_length=1, max_length=MAX_URI, repr=False)

    @field_validator("uri")
    @classmethod
    def validate_uri(cls, value: str, info: ValidationInfo) -> str:
        return feed_url(value) if info.data.get("type") == LinkKind.SUB else connection_uri(value)

    @property
    def identity(self) -> tuple[LinkKind, str]:
        return self.type, self.uri


class Assignment(Value):
    trial: bool = Field(default=False, strict=True)
    offer_keys: tuple[CatalogKey, ...] = ()

    @field_validator("offer_keys")
    @classmethod
    def unique_keys(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if len(set(value)) != len(value):
            raise ValueError("An assignment contains duplicate tariff identities")
        return value


class SourceInput(Value):
    name: str = Field(strict=True, min_length=1, max_length=60, repr=False)
    kind: Kind
    delivery: Delivery
    source_url: str | None = Field(default=None, strict=True, max_length=MAX_URI, repr=False)
    links: tuple[Link, ...] = Field(min_length=1, max_length=MAX_LINKS, repr=False)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return source_name(value)

    @field_validator("source_url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        return feed_url(value) if value is not None else None

    @model_validator(mode="after")
    def consistent_delivery(self) -> SourceInput:
        if (self.kind == Kind.URL) != (self.source_url is not None):
            raise ValueError("Only URL sources have a feed URL")
        if len({link.identity for link in self.links}) != len(self.links):
            raise ValueError("A source contains duplicate connection keys")
        if self.delivery == Delivery.SUB:
            if self.kind != Kind.URL or len(self.links) != 1:
                raise ValueError("A native subscription contains one source URL")
            if self.links[0].type != LinkKind.SUB or self.links[0].uri != self.source_url:
                raise ValueError("A native subscription preserves its exact source URL")
        elif any(link.type != LinkKind.EXTERNAL for link in self.links):
            raise ValueError("External Link delivery contains only connection keys")
        return self


class Definition(SourceInput):
    enabled: bool = Field(default=True, strict=True)
    assignment: Assignment = Assignment()


@dataclass(frozen=True)
class PreparedSource:
    value: SourceInput = field(repr=False)
    checked_at: datetime


@dataclass(frozen=True)
class Source:
    id: int
    revision: int
    value: Definition | None = field(repr=False)
    checked_at: datetime | None
    check_ok: bool | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Catalog:
    revision: int
    sources: tuple[Source, ...] = field(repr=False)


def require_capacity(definitions: tuple[Definition, ...]) -> None:
    if len(definitions) > MAX_SOURCES:
        raise SourceCapacity()
    populations = {key for value in definitions for key in value.assignment.offer_keys}
    assigned = [
        tuple(value for value in definitions if key in value.assignment.offer_keys)
        for key in populations
    ]
    assigned.append(tuple(value for value in definitions if value.assignment.trial))
    for values in assigned:
        unique = {link.identity: link for value in values if value.enabled for link in value.links}
        if (
            len(unique) > MAX_ASSIGNED_LINKS
            or sum(len(link.uri.encode("utf-8")) + 96 for link in unique.values())
            > MAX_ASSIGNED_BYTES
        ):
            raise SourceCapacity()
