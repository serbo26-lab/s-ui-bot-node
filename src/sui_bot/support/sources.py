"""Accepted private input records exact Telegram source IDs in its save transaction."""

import hashlib

import aiosqlite

from sui_bot.identifiers import positive


def subject_hash(value: str | None) -> str | None:
    return None if value is None else hashlib.sha256(value.encode("utf-8")).hexdigest()


async def remember(
    connection: aiosqlite.Connection,
    form_id: str,
    actor_id: int,
    source_message_id: int,
    *,
    topic: str | None = None,
) -> None:
    positive(actor_id)
    positive(source_message_id)
    await connection.execute(
        "INSERT INTO support_original_sources(form_id,actor_id,source_message_id,"
        "content_revision,topic_hash) VALUES(?,?,?,1,?)",
        (form_id, actor_id, source_message_id, subject_hash(topic)),
    )


async def album_part(
    connection: aiosqlite.Connection,
    actor_id: int,
    source_message_id: int,
    message_id: int,
    revision: int,
) -> None:
    await connection.execute(
        "INSERT INTO support_original_sources(form_id,actor_id,source_message_id,"
        "content_revision) SELECT f.id,f.actor_id,?,? FROM support_forms f "
        "WHERE f.actor_id=? AND f.result_message_id=? AND f.phase='saved' "
        "AND EXISTS(SELECT 1 FROM support_original_sources initial "
        "WHERE initial.form_id=f.id AND initial.topic_hash IS NULL)",
        (source_message_id, revision, actor_id, message_id),
    )
