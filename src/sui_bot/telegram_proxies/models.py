"""Explicit global and per-entry visibility preserve legacy catalog identities."""

from dataclasses import dataclass, field
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from sui_bot.content.labels import validate_button_label
from sui_bot.content.urls import validate_button_url


class Audience(StrEnum):
    PAID = "paid_only"
    ACCESS = "paid_or_trial"


class Mode(StrEnum):
    INHERIT = "inherit"
    PUBLIC = "public"
    PAID = "paid_only"
    ACCESS = "paid_or_trial"


class ProxyUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The proxy catalog or selected entry is unavailable")


class ProxyConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The proxy catalog changed; review its current revision")


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    enabled: bool = Field(strict=True)
    audience: Audience = Audience.PAID


class Value(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)
    title: str = Field(strict=True, min_length=1, max_length=64, repr=False)
    url: str = Field(strict=True, min_length=1, max_length=2048, repr=False)
    enabled: bool = Field(default=True, strict=True)
    mode: Mode = Mode.INHERIT

    @field_validator("title")
    @classmethod
    def label(cls, value: str) -> str:
        return validate_button_label(value)

    @field_validator("url")
    @classmethod
    def destination(cls, value: str) -> str:
        validate_button_url(value)
        return value


@dataclass(frozen=True)
class Entry:
    id: int
    value: Value


@dataclass(frozen=True)
class Catalog:
    revision: int
    settings: Settings
    entries: tuple[Entry, ...]


@dataclass(frozen=True)
class Rights:
    paid: bool = False
    trial: bool = False
    available: bool = True


@dataclass(frozen=True)
class PublicCatalog:
    revision: int
    entries: tuple[Entry, ...] = field(repr=False)
    rights_available: bool


def visible(catalog: Catalog, rights: Rights) -> PublicCatalog:
    if not catalog.settings.enabled:
        raise ProxyUnavailable()
    entries = []
    for item in catalog.entries:
        if not item.value.enabled:
            continue
        mode = item.value.mode
        if mode == Mode.INHERIT:
            mode = Mode(catalog.settings.audience.value)
        if mode == Mode.PUBLIC or (
            rights.available and (rights.paid or (mode == Mode.ACCESS and rights.trial))
        ):
            entries.append(item)
    return PublicCatalog(catalog.revision, tuple(entries), rights.available)
