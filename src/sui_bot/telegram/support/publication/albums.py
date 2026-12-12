"""Find displayed album revisions enriched after their complete presentation."""

from dataclasses import dataclass, field

from sui_bot.navigation.repository import NavigationRepository


@dataclass(frozen=True)
class AlbumView:
    token: str = field(repr=False)
    actor_id: int = field(repr=False)
    message_id: int
    requires_admin: bool


async def changed(navigation: NavigationRepository) -> tuple[AlbumView, ...]:
    async with (
        navigation.database.connect() as connection,
        connection.execute(
            "SELECT v.token,v.actor_id,v.message_id,v.requires_admin "
            "FROM support_presentations p JOIN navigation_messages n "
            "ON n.active_token IN (p.view_token,p.footer_token) "
            "JOIN navigation_views v ON v.token=n.active_token "
            "WHERE p.phase='complete' AND v.closed_at IS NULL AND EXISTS ("
            "SELECT 1 FROM json_each(p.displayed_json) d JOIN support_messages m "
            "ON m.id=json_extract(d.value,'$[0]') WHERE m.content_type='album' "
            "AND m.content_revision>json_extract(d.value,'$[1]')) "
            "ORDER BY p.rowid LIMIT 32"
        ) as cursor,
    ):
        return tuple(
            AlbumView(row[0], row[1], row[2], bool(row[3])) for row in await cursor.fetchall()
        )
