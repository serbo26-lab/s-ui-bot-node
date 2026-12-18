"""Telegram TXT input stays in bounded memory; no server file is uploaded or replaced."""

import asyncio
from collections.abc import Buffer
from io import BytesIO

from aiogram.types import Message

from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.external_sources.fetch import CHUNK_BYTES, TOTAL_SECONDS
from sui_bot.telegram.incoming import message_text


class BoundedBytes(BytesIO):
    def write(self, value: Buffer, /) -> int:
        if self.tell() + memoryview(value).nbytes > MAX_BYTES:
            raise ValueError("An external source document exceeds its input limit")
        return super().write(value)


async def incoming(message: Message, *, document_allowed: bool) -> bytes | str:
    if message.document is None:
        return message_text(message).text
    document = message.document
    if (
        not document_allowed
        or not (document.file_name or "").lower().endswith(".txt")
        or (document.file_size is not None and document.file_size > MAX_BYTES)
    ):
        raise ValueError("An external source requires a bounded TXT document")
    bot = message.bot
    if bot is None:
        raise ValueError("Telegram document input requires its bound bot")
    async with asyncio.timeout(TOTAL_SECONDS):
        file = await bot.get_file(document.file_id)
        if not file.file_path or (file.file_size is not None and file.file_size > MAX_BYTES):
            raise ValueError("An external source document is unavailable or too large")
        with BoundedBytes() as content:
            await bot.download_file(file.file_path, destination=content, chunk_size=CHUNK_BYTES)
            return content.getvalue()
