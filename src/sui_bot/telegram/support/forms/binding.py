"""A saved reply may replace only its original card or its own inline controls."""

import aiosqlite

from sui_bot.navigation.models import NavigationUnavailable


async def source_token(
    connection: aiosqlite.Connection,
    form_id: str,
    actor_id: int,
    origin: str,
    message_id: int,
) -> str:
    async with connection.execute(
        "SELECT n.active_token FROM navigation_messages n WHERE n.actor_id=? "
        "AND n.chat_id=? AND n.message_id=?",
        (actor_id, actor_id, message_id),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise NavigationUnavailable()
    current = str(row[0])
    if current == origin:
        return current
    async with connection.execute(
        "SELECT 1 FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
        "JOIN navigation_views v ON v.token=u.prompt_token WHERE f.id=? AND f.actor_id=? "
        "AND f.origin_token=? AND v.token=? AND v.parent_token=? AND v.actor_id=f.actor_id "
        "AND v.message_id=? AND json_extract(v.state_json,'$.params.inline')=1 "
        "AND json_extract(v.state_json,'$.params.form_id')=f.id AND v.closed_at IS NULL",
        (form_id, actor_id, origin, current, origin, message_id),
    ) as cursor:
        if await cursor.fetchone() is None:
            raise NavigationUnavailable()
    return current
