"""Local mapping changes and saved-form receipts commit in the same input transaction."""

import re
from datetime import datetime

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog.binding.models import BindingForm, GroupBinding, GroupUnavailable
from sui_bot.catalog.models import CatalogConflict
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.interaction.models import InputContext
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def require_source(
    connection: aiosqlite.Connection, origin: View, key: str, revision: int, now: datetime
) -> None:
    positive(revision)
    if not origin.requires_admin:
        raise NavigationUnavailable()
    await require_current(connection, origin, now=now)
    row = await draft_store.require_draft(connection, key)
    if row["revision"] != revision:
        raise CatalogConflict()


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> BindingForm:
    positive(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", form_id):
        raise GroupUnavailable()
    async with connection.execute(
        "SELECT * FROM catalog_native_binding_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase='preview' AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise GroupUnavailable()
    return BindingForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        row["offer_key"],
        row["base_revision"],
        row["panel_key"],
        NativeGroupFacts.model_validate_json(row["group_json"]),
        row["revision"],
        row["phase"],
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
    )


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE catalog_native_binding_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase='preview'",
        (context.reference, context.actor_id),
    )


async def apply(connection: aiosqlite.Connection, form: BindingForm, *, now: datetime) -> str:
    timestamp = to_timestamp(now)
    await draft_store.require_draft(connection, form.offer_key)
    await draft_store.touch(connection, form.offer_key, form.base_revision, timestamp)
    await connection.execute(
        "INSERT INTO catalog_native_group_bindings(offer_key,panel_key,group_name,"
        "group_fingerprint,verified_at) "
        "VALUES(?,?,?,?,?) ON CONFLICT(offer_key) DO UPDATE SET panel_key=excluded.panel_key,"
        "group_name=excluded.group_name,group_fingerprint=excluded.group_fingerprint,"
        "verified_at=excluded.verified_at",
        (form.offer_key, form.panel_key, form.group.name, form.group.fingerprint(), timestamp),
    )
    await connection.execute(
        "UPDATE catalog_native_binding_forms SET phase='saved',saved_from_revision=revision,"
        "revision=revision+1 WHERE id=?",
        (form.id,),
    )
    return form.offer_key


async def binding(connection: aiosqlite.Connection, key: str) -> GroupBinding | None:
    async with connection.execute(
        "SELECT * FROM catalog_native_group_bindings WHERE offer_key=?", (key,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    return GroupBinding(
        row["offer_key"],
        row["panel_key"],
        row["group_name"],
        row["group_fingerprint"],
        from_timestamp(row["verified_at"]),
    )
