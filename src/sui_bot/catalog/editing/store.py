"""Owner/revision checks, input values and caller-owned catalog save transitions."""

import re

import aiosqlite

from sui_bot.catalog import draft_store
from sui_bot.catalog import rows as catalog_rows
from sui_bot.catalog.editing.models import EditField, EditForm, EditPhase, EditUnavailable
from sui_bot.catalog.models import CatalogConflict, OfferMetadata
from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.models import RichText, utf16_length
from sui_bot.identifiers import positive
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp


def from_row(row: aiosqlite.Row) -> EditForm:
    return EditForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        EditField(row["selected"]),
        row["offer_key"],
        row["base_revision"],
        row["revision"],
        EditPhase(row["phase"]),
        decode_text(row["value_text"], row["entities_json"]),
        from_timestamp(row["expires_at"]),
        row["result_key"],
        row["saved_from_revision"],
    )


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> EditForm:
    positive(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", form_id):
        raise EditUnavailable()
    async with connection.execute(
        "SELECT * FROM catalog_edit_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('input','preview') AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise EditUnavailable()
    return from_row(row)


def expect(form: EditForm, revision: int, *phases: EditPhase) -> None:
    positive(revision)
    if form.revision != revision or form.phase not in phases:
        raise EditUnavailable()


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE catalog_edit_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('input','preview')",
        (context.reference, context.actor_id),
    )


def validated_value(form: EditForm, value: RichText) -> RichText:
    if form.selected != EditField.DESCRIPTION:
        return RichText(OfferMetadata(title=value.text).title)
    if utf16_length(value.text) > 32768:
        raise ValueError("Catalog description exceeds the supported editor size")
    return value


async def preview(connection: aiosqlite.Connection, form: EditForm, value: RichText) -> None:
    await connection.execute(
        "UPDATE catalog_edit_forms SET phase='preview',value_text=?,entities_json=?,"
        "revision=revision+1 WHERE id=?",
        (value.text, encode_entities(value), form.id),
    )


async def initial_value(
    connection: aiosqlite.Connection, selected: EditField, key: str | None, revision: int | None
) -> RichText:
    if selected == EditField.NEW:
        return RichText("")
    if key is None or revision is None:
        raise EditUnavailable()
    positive(revision)
    row = await draft_store.require_draft(connection, draft_store.KEY.validate_python(key))
    if row["revision"] != revision:
        raise CatalogConflict()
    return (
        RichText(row["title"])
        if selected == EditField.TITLE
        else catalog_rows.metadata(row).description
    )
