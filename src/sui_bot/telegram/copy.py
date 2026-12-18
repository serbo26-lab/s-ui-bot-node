"""SQL-backed rich copy and timezone formatting shared by feature presenters."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from zoneinfo import ZoneInfo

from sui_bot.config import DEFAULT_TIMEZONE
from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.content.repository import ContentRepository

DISPLAY_TIMEZONE = ContextVar("display_timezone", default=DEFAULT_TIMEZONE)


@contextmanager
def display_timezone(name: str) -> Iterator[None]:
    token = DISPLAY_TIMEZONE.set(name)
    try:
        yield
    finally:
        DISPLAY_TIMEZONE.reset(token)


class SqlCopy:
    def __init__(self, content: ContentRepository, timezone: str | None = None) -> None:
        self.content = content
        self.timezone = ZoneInfo(DISPLAY_TIMEZONE.get() if timezone is None else timezone)

    async def text(self, key: str) -> str:
        return (await self.content.get(key)).text

    async def fill(self, key: str, **values: str | RichText) -> RichText:
        return render(await self.content.get(key), values)

    async def format_time(self, value: datetime, format_key: str) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Display requires a timezone-aware timestamp")
        return value.astimezone(self.timezone).strftime(await self.text(format_key))
