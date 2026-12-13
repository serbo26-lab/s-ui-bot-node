"""A compact edit protects the actual history or its own inline generation."""

import aiosqlite

PENDING = (
    "SELECT 1 FROM screen_presentations compact "
    "JOIN screen_replacement_sources source ON source.view_token=compact.view_token "
    "JOIN navigation_messages live ON live.active_token=compact.view_token "
    "WHERE compact.phase='pending' AND compact.actor_id=p.actor_id "
    "AND compact.message_id=p.shown_message_id "
    "AND (source.source_token IN (p.view_token,p.footer_token) OR EXISTS("
    "SELECT 1 FROM support_form_ui u JOIN support_forms f ON f.id=u.form_id "
    "WHERE u.prompt_token=source.source_token "
    "AND f.actor_id=p.actor_id AND f.origin_token IN (p.view_token,p.footer_token))) "
)


async def pending(connection: aiosqlite.Connection, token: str) -> bool:
    async with connection.execute(
        "SELECT 1 FROM support_presentations p WHERE p.view_token=? AND EXISTS(" + PENDING + ")",
        (token,),
    ) as cursor:
        return await cursor.fetchone() is not None
