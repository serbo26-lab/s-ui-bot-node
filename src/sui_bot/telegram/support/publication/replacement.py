"""Detach only the confirmed replaced history or its finished inline input."""

import aiosqlite

from sui_bot.navigation.repository import deactivate_context


async def deactivate_replaced(
    connection: aiosqlite.Connection, token: str, *, keep_message_id: int
) -> None:
    async with connection.execute(
        "SELECT v.token FROM support_presentations p JOIN navigation_views v "
        "ON v.actor_id=p.actor_id AND v.chat_id=p.actor_id "
        "JOIN navigation_messages n ON n.active_token=v.token "
        "WHERE p.view_token=? AND v.message_id<>? AND v.closed_at IS NULL "
        "AND (v.token IN (p.view_token,p.footer_token) OR EXISTS("
        "SELECT 1 FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
        "WHERE u.prompt_token=v.token AND f.actor_id=p.actor_id "
        "AND f.origin_token IN (p.view_token,p.footer_token) "
        "AND f.phase IN ('saved','cancelled'))) ",
        (token, keep_message_id),
    ) as cursor:
        previous = await cursor.fetchall()
    for row in previous:
        await deactivate_context(connection, row[0])
