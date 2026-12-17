"""Source form state participates in the shared bot-only input transaction."""

import re
from datetime import datetime

import aiosqlite
from pydantic import ValidationError

from sui_bot.external_sources import check_store, store
from sui_bot.external_sources.edit_models import Draft, EditUnavailable, Form, Request
from sui_bot.external_sources.models import SourceUnavailable
from sui_bot.identifiers import positive
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp

FEATURE = "external_source.edit"
SCHEMA = (
    """CREATE TABLE external_source_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        request_json TEXT NOT NULL CHECK(json_valid(request_json)),
        draft_json TEXT NOT NULL CHECK(json_valid(draft_json)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN
          ('delivery','name','payload','assignment','preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        result_key TEXT,
        CHECK((phase='saved' AND result_key IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND result_key IS NULL AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX external_source_form_expiry ON external_source_forms(phase,expires_at)",
)


async def find(
    connection: aiosqlite.Connection, identifier: str, actor: int, timestamp: int
) -> Form:
    positive(actor)
    if not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise EditUnavailable()
    async with connection.execute(
        "SELECT * FROM external_source_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('delivery','name','payload','assignment','preview') "
        "AND expires_at>?))",
        (identifier, actor, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise EditUnavailable()
    try:
        request = Request.model_validate_json(row["request_json"])
        draft = Draft.model_validate_json(row["draft_json"])
    except ValidationError:
        raise EditUnavailable() from None
    return Form(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        request,
        row["revision"],
        row["phase"],
        draft,
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
        row["result_key"],
    )


async def starting_value(connection: aiosqlite.Connection, request: Request) -> Draft:
    await store.require(connection, request.revision)
    if request.action == "add":
        return Draft()
    if request.target is None:
        raise EditUnavailable()
    source = await store.find(connection, request.target)
    if source.value is None:
        raise SourceUnavailable()
    value = source.value
    if request.action == "enabled":
        value = value.model_copy(update={"enabled": not value.enabled})
    return Draft(delivery=value.delivery, name=value.name, value=value)


async def stage(connection: aiosqlite.Connection, form: Form, draft: Draft, phase: str) -> Form:
    await connection.execute(
        "UPDATE external_source_forms SET draft_json=?,phase=?,revision=revision+1 WHERE id=?",
        (draft.model_dump_json(), phase, form.id),
    )
    # The caller already checked the live form and coordinator expiry.
    return await find(connection, form.id, form.actor_id, 0)


async def apply(connection: aiosqlite.Connection, form: Form, now: datetime) -> str:
    if form.phase != "preview":
        raise EditUnavailable()
    request, draft = form.request, form.draft
    if request.action == "add":
        identifier = await store.add(connection, draft.input_value(), request.revision, now)
    else:
        if request.target is None:
            raise EditUnavailable()
        identifier = request.target
        if request.action == "remove":
            await store.remove(connection, identifier, request.revision, now)
        else:
            await store.edit(connection, identifier, draft.definition(), request.revision, now)
    if request.action in {"add", "input"}:
        if draft.checked_at is None:
            raise EditUnavailable()
        current = await store.find(connection, identifier)
        await check_store.checked(
            connection, identifier, draft.input_value().links, current.revision, draft.checked_at
        )
    await connection.execute(
        "UPDATE external_source_forms SET phase='saved',saved_from_revision=revision,"
        "revision=revision+1,result_key=? WHERE id=?",
        (str(identifier), form.id),
    )
    return str(identifier)


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await cancel(connection, context.reference, context.actor_id)


async def cancel(connection: aiosqlite.Connection, identifier: str, actor: int) -> None:
    await connection.execute(
        "UPDATE external_source_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN "
        "('delivery','name','payload','assignment','preview')",
        (identifier, actor),
    )
