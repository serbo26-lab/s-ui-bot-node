"""Synthetic Telegram files verify actual bounded bytes, not just reported metadata."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import Chat, Document, Message

from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.telegram.external_sources import documents
from sui_bot.telegram.external_sources.documents import incoming
from tests.test_external_source_input import VLESS


def message(*, filename="example.txt", size=None, raw=None):
    value = Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=Chat(id=100, type="private"),
        document=Document(
            file_id="synthetic-file",
            file_unique_id="synthetic-file",
            file_name=filename,
            file_size=size,
        ),
    )
    bot = SimpleNamespace(
        get_file=AsyncMock(
            return_value=SimpleNamespace(file_path="documents/example.txt", file_size=size)
        )
    )

    async def download(path, *, destination, chunk_size):
        assert chunk_size <= 16 * 1024
        body = raw if raw is not None else VLESS.encode()
        for offset in range(0, len(body), chunk_size):
            destination.write(body[offset : offset + chunk_size])
        destination.seek(0)

    bot.download_file = AsyncMock(side_effect=download)
    return value.as_(bot), bot


async def test_txt_preserves_exact_bytes_and_does_not_create_a_server_file():
    raw = ("\ufeff" + VLESS + "\n").encode()
    value, bot = message(filename="Example.TXT", size=len(raw), raw=raw)
    assert await incoming(value, document_allowed=True) == raw
    bot.get_file.assert_awaited_once_with("synthetic-file")
    assert bot.download_file.await_args.args == ("documents/example.txt",)


@pytest.mark.parametrize(
    "filename,size,allowed",
    [
        ("example.json", None, True),
        ("example.txt", MAX_BYTES + 1, True),
        ("example.txt", None, False),
    ],
)
async def test_wrong_document_metadata_is_rejected_before_fetch(filename, size, allowed):
    value, bot = message(filename=filename, size=size)
    with pytest.raises(ValueError):
        await incoming(value, document_allowed=allowed)
    bot.get_file.assert_not_awaited()
    bot.download_file.assert_not_awaited()


async def test_false_small_metadata_cannot_bypass_actual_stream_limit():
    value, bot = message(size=1, raw=b"x" * (MAX_BYTES + 1))
    with pytest.raises(ValueError):
        await incoming(value, document_allowed=True)
    bot.download_file.assert_awaited_once()


@pytest.mark.parametrize("path,size", [(None, 1), ("documents/example.txt", MAX_BYTES + 1)])
async def test_get_file_response_is_rechecked_before_download(path, size):
    value, bot = message(size=1)
    bot.get_file.return_value = SimpleNamespace(file_path=path, file_size=size)
    with pytest.raises(ValueError):
        await incoming(value, document_allowed=True)
    bot.download_file.assert_not_awaited()


@pytest.mark.parametrize("cancel", [False, True])
async def test_document_deadline_and_cancellation_stop_download(monkeypatch, cancel):
    value, bot = message()
    entered, finish = asyncio.Event(), asyncio.Event()

    async def stalled(*args, **kwargs):
        entered.set()
        await finish.wait()

    bot.download_file.side_effect = stalled
    if not cancel:
        monkeypatch.setattr(documents, "TOTAL_SECONDS", 0.05)
    task = asyncio.create_task(incoming(value, document_allowed=True))
    await asyncio.wait_for(entered.wait(), 2)
    try:
        if cancel:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        else:
            with pytest.raises(TimeoutError):
                await task
    finally:
        finish.set()


async def test_plain_text_does_not_need_a_file_request_or_bot_binding():
    value = Message(
        message_id=1, date=datetime.now(UTC), chat=Chat(id=100, type="private"), text=VLESS
    )
    assert await incoming(value, document_allowed=True) == VLESS
