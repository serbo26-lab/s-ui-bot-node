"""A skipped automatic edit must not occupy the first bounded batch forever."""

from datetime import datetime

from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp

UNCHECKED = (
    " AND NOT EXISTS(SELECT 1 FROM support_refresh_checks checked "
    "WHERE checked.source_token=v.token AND checked.revision>=t.revision) "
)


async def skip(database: Database, token: str, revision: int, *, now: datetime) -> None:
    async with database.transaction() as connection:
        await connection.execute(
            "INSERT INTO support_refresh_checks(source_token,revision) "
            "SELECT v.token,t.revision FROM navigation_views v "
            "JOIN navigation_messages n ON n.active_token=v.token "
            "JOIN support_tickets t ON t.id=COALESCE("
            "json_extract(v.state_json,'$.params.ticket_id'),(SELECT f.ticket_id "
            "FROM support_forms f WHERE f.id=json_extract(v.state_json,'$.params.form_id') "
            "AND f.actor_id=v.actor_id)) WHERE v.token=? AND t.revision=? "
            "AND v.closed_at IS NULL AND v.expires_at>? "
            "ON CONFLICT(source_token) DO UPDATE SET revision=excluded.revision "
            "WHERE excluded.revision>support_refresh_checks.revision",
            (token, revision, to_timestamp(now)),
        )
