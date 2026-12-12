"""Only a complete accessible page for the original actor can authorize deletion."""

from datetime import datetime

import aiosqlite
from aiogram.methods import DeleteMessage

from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.requests import freeze

SCOPE = "support.original_input"
PROVEN = (
    "SELECT s.id,s.actor_id,s.source_message_id,f.requires_admin,f.ticket_id "
    "FROM support_original_sources s JOIN support_forms f ON f.id=s.form_id "
    "JOIN support_presentations p ON p.actor_id=f.actor_id AND p.ticket_id=f.ticket_id "
    "AND p.requires_admin=f.requires_admin "
    "WHERE f.phase='saved' AND p.phase='complete' "
    "AND (s.topic_hash IS NULL OR s.topic_hash=p.subject_hash) "
    "AND EXISTS(SELECT 1 FROM json_each(p.accessible_json) rendered "
    "WHERE json_extract(rendered.value,'$[0]')=f.result_message_id "
    "AND json_extract(rendered.value,'$[1]')>=s.content_revision) "
)


async def queue(connection: aiosqlite.Connection, token: str, now: datetime) -> None:
    async with connection.execute(
        PROVEN + "AND p.view_token=? AND NOT EXISTS(SELECT 1 FROM support_input_cleanup c "
        "WHERE c.source_id=s.id) ORDER BY s.id LIMIT 128",
        (token,),
    ) as cursor:
        sources = await cursor.fetchall()
    for source in sources:
        method = DeleteMessage(chat_id=source["actor_id"], message_id=source["source_message_id"])
        job = await store.enqueue(
            connection,
            SCOPE,
            str(source["id"]),
            source["actor_id"],
            [freeze(method, source["actor_id"])],
            now,
        )
        await connection.execute(
            "INSERT INTO support_input_cleanup(source_id,proof_token,job_id) VALUES(?,?,?)",
            (source["id"], token, job.id),
        )
