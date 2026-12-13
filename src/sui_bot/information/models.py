"""Bounded information settings and public links contain no customer identity."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from sui_bot.content.models import utf16_length
from sui_bot.content.urls import validate_button_url

MAX_LINKS = 32
LinkId = Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{32}$")]


def validate_link_label(value: str) -> str:
    if (
        not value.strip()
        or utf16_length(value) > 64
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise ValueError("An information button needs a short single-line label")
    return value


def validate_link_url(value: str) -> str:
    if utf16_length(value) > 2048:
        raise ValueError("An information URL must fit its complete native preview")
    validate_button_url(value)
    return value


class InformationConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Information changed; review its current revision")


class InformationUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Information or its selected link is unavailable")


class Visibility(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    enabled: bool = Field(strict=True)
    feedback_enabled: bool = Field(strict=True)


class LinkValue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    label: str = Field(strict=True, min_length=1, max_length=64, repr=False)
    url: str = Field(strict=True, min_length=1, max_length=2048, repr=False)
    enabled: bool = Field(default=True, strict=True)

    @field_validator("label")
    @classmethod
    def single_line(cls, value: str) -> str:
        return validate_link_label(value)

    @field_validator("url")
    @classmethod
    def destination(cls, value: str) -> str:
        return validate_link_url(value)


@dataclass(frozen=True)
class Link:
    id: str
    value: LinkValue


@dataclass(frozen=True)
class InformationSettings:
    revision: int
    visibility: Visibility


@dataclass(frozen=True)
class Information:
    revision: int
    visibility: Visibility
    links: tuple[Link, ...]
