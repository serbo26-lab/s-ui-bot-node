"""Platform-independent customer and directory values."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

TelegramId = Annotated[int, Field(strict=True, gt=0, le=9_223_372_036_854_775_807)]
Username = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_]{1,64}$")]


class TelegramIdentity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    telegram_id: TelegramId
    username: Username | None
    first_name: str = Field(max_length=256)
    last_name: str | None = Field(default=None, max_length=256)
    language_code: str | None = Field(default=None, max_length=32)


@dataclass(frozen=True)
class Customer:
    reference: str
    telegram_id: int
    username: str | None
    first_name: str
    last_name: str | None
    language_code: str | None
    first_seen_at: datetime | None
    last_seen_at: datetime


@dataclass(frozen=True)
class DirectoryPosition:
    last_seen_at: datetime
    telegram_id: int


@dataclass(frozen=True)
class DirectoryPage:
    customers: tuple[Customer, ...]
    total: int
    next_position: DirectoryPosition | None
