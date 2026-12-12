"""SQL support copy and the configured IANA timezone; no product text in handlers."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sui_bot.content.models import RichText
from sui_bot.content.rendering import render
from sui_bot.content.repository import ContentRepository


class SupportCopy:
    def __init__(self, content: ContentRepository, timezone: str = "Europe/Moscow") -> None:
        self.content, self.timezone = content, ZoneInfo(timezone)

    async def text(self, key: str) -> str:
        return (await self.content.get(key)).text

    async def fill(self, key: str, **values: str | RichText) -> RichText:
        return render(await self.content.get(key), values)

    async def stamp(self, value: datetime) -> str:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Support display requires a timezone-aware timestamp")
        return value.astimezone(self.timezone).strftime(await self.text("support.date_format"))
