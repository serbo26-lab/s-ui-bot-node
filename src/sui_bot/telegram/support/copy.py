"""SQL support copy and the configured IANA timezone; no product text in handlers."""

from datetime import datetime

from sui_bot.telegram.copy import SqlCopy


class SupportCopy(SqlCopy):
    async def stamp(self, value: datetime) -> str:
        return await self.format_time(value, "support.date_format")
