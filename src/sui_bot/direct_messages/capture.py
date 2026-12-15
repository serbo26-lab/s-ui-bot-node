"""Transaction-local transitions keep lookup and text validation separate."""

import aiosqlite

from sui_bot.content.codec import encode_entities
from sui_bot.content.models import RichText, utf16_length
from sui_bot.direct_messages import store
from sui_bot.direct_messages.models import (
    Capture,
    DirectMessageUnavailable,
    Form,
    Problem,
    Recipient,
)
from sui_bot.interaction.models import Change


def text_problem(value: RichText | None) -> Problem | None:
    if value is None:
        return "text_only"
    if not value.text.strip():
        return "empty_text"
    if utf16_length(value.text) > 4096:
        return "text_too_long"
    return None


async def recipient(
    connection: aiosqlite.Connection,
    form: Form,
    result: Recipient | str | None,
    problem: Problem | None,
    timestamp: int,
) -> Change[Capture]:
    if problem is not None:
        return Change(Capture(problem=problem), True)
    if isinstance(result, Recipient):
        await store.select_recipient(connection, form.id, result)
        awaiting = True
    elif isinstance(result, str):
        await connection.execute(
            "UPDATE direct_message_forms SET phase='choose',query=?,revision=revision+1 WHERE id=?",
            (result, form.id),
        )
        awaiting = False
    else:
        raise DirectMessageUnavailable()
    updated = await store.find(connection, form.id, form.actor_id, timestamp)
    return Change(Capture(updated), awaiting)


async def body(
    connection: aiosqlite.Connection, form: Form, value: RichText | None, timestamp: int
) -> Change[Capture]:
    if value is None:
        return Change(Capture(problem="text_only"), True)
    error = text_problem(value)
    if error is not None:
        return Change(Capture(problem=error), True)
    await connection.execute(
        "UPDATE direct_message_forms SET phase='preview',body_text=?,entities_json=?,"
        "revision=revision+1 WHERE id=?",
        (value.text, encode_entities(value), form.id),
    )
    updated = await store.find(connection, form.id, form.actor_id, timestamp)
    return Change(Capture(updated), False)
