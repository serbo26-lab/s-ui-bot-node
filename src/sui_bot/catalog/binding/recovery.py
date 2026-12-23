"""Close one obsolete transfer claim after a separately confirmed, read-only observation."""

import hashlib
import json
from pathlib import Path

import aiosqlite

from sui_bot.catalog.binding.models import GroupChanged
from sui_bot.catalog.binding.transfers import aliases, protected
from sui_bot.catalog.group_facts import verified_group
from sui_bot.config import load_settings
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.native.changes import ExistingEdit, fingerprint
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.migration.stage import require_active
from sui_bot.service import ownership
from sui_bot.service import protected as private_file
from sui_bot.storage.database import Database
from sui_bot.subscriptions.markers import paid_markers


async def interrupted(conn: aiosqlite.Connection, key: str, index: int) -> aiosqlite.Row:
    async with conn.execute(
        "SELECT m.client_id,m.source_hash,m.target,m.transfer_id,b.offer_key,b.revision,"
        "b.old_group,b.new_group,b.group_hash,b.approved_at FROM access_maintenance m "
        "JOIN binding_transfers b ON b.id=m.transfer_id AND b.panel_key=m.panel_key "
        "JOIN catalog_native_group_bindings g ON g.offer_key=b.offer_key AND "
        "g.panel_key=b.panel_key AND g.group_name=b.new_group AND g.group_fingerprint=b.group_hash "
        "WHERE m.id=? AND m.panel_key=? AND m.phase='claimed' AND m.grant_id IS NULL "
        "AND NOT EXISTS(SELECT 1 FROM native_edit_receipts WHERE maintenance=m.id)",
        (index, key),
    ) as cur:
        row = await cur.fetchone()
    if not row or await protected(conn, row["client_id"]):
        raise GroupChanged()
    edit = ExistingEdit.model_validate_json(row["target"])
    markers = paid_markers(edit.desc, await aliases(conn, row["offer_key"]))
    if not markers or markers.offer_key != row["offer_key"]:
        raise GroupChanged()
    return row


async def observed_revision(
    panel: NativePanelClient, row: aiosqlite.Row, db: Database | None = None
) -> str:
    edit = ExistingEdit.model_validate_json(row["target"])
    if (
        edit.reset
        or edit.client_id != row["client_id"]
        or edit.before != row["source_hash"]
        or edit.group != row["new_group"]
    ):
        raise GroupChanged()
    facts = await verified_group(
        panel, panel.settings.key, edit.group, db, "plan:" + row["offer_key"]
    )
    if not facts.ready or facts.fingerprint() != row["group_hash"]:
        raise GroupChanged()
    pin = await panel.client_for_save(edit.client_id)
    original = pin.client.model_copy(update={"group": row["old_group"]})
    if not edit.applied(pin.client) or fingerprint(original) != edit.before:
        raise GroupChanged()
    return pin.revision


async def reconcile(
    db: Database,
    panel: NativePanelClient,
    key: str,
    index: int,
    confirmation: str | None = None,
) -> dict[str, str | int]:
    """The CLI owns both local locks. No HTTP request runs inside a SQL transaction."""
    positive(index)
    if key != panel.settings.key or not panel.settings.conditional_client_writes:
        raise GroupChanged()
    async with db.connect() as conn:
        await conn.execute("BEGIN")
        row = await interrupted(conn, key, index)
    revision = await observed_revision(panel, row, db)
    file = db.path.stat()
    identity = [file.st_dev, file.st_ino, key, panel.settings.api_url, index, list(row), revision]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    if confirmation is None:
        return {"item": index, "state": "target_observed", "sha256": digest}
    if confirmation != digest:
        raise GroupChanged()
    async with db.transaction() as conn:
        if await interrupted(conn, key, index) != row:
            raise GroupChanged()
        # Never invent a transport receipt. Keep the approved transfer and its frozen target.
        async with conn.execute(
            "UPDATE access_maintenance SET phase='superseded' WHERE id=? AND phase='claimed'",
            (index,),
        ) as cur:
            if cur.rowcount != 1:
                raise GroupChanged()
    return {"item": index, "state": "superseded"}


async def run(config: Path, index: int, confirmation: str | None) -> dict[str, str | int]:
    private_file(config)
    settings = load_settings(config)
    if settings.panel is None:
        raise GroupChanged()
    private_file(settings.database)
    private_file(settings.panel.token_file)
    with ownership(settings.database, settings.telegram.expected_bot_id):
        db = Database(settings.database)
        await require_active(db)
        async with NativePanelClient(settings.panel) as panel:
            return await reconcile(db, panel, settings.panel.key, index, confirmation)
