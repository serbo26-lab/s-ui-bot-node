"""Confirmation applies only bot URL metadata in the shared input transaction."""

import re
from datetime import datetime

import aiosqlite

from sui_bot.content.labels import validate_button_label
from sui_bot.content.urls import validate_displayed_url
from sui_bot.identifiers import positive
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp
from sui_bot.telegram_proxies import store
from sui_bot.telegram_proxies.edit_models import (
    GLOBAL_ACTIONS,
    Draft,
    EditUnavailable,
    Form,
    Request,
)

FEATURE = "telegram_proxy.edit"
INPUT_PHASES = frozenset({"title", "url"})

SCHEMA = (
    """CREATE TABLE telegram_proxy_forms (
        id TEXT PRIMARY KEY CHECK(length(id)=32),
        actor_id INTEGER NOT NULL CHECK(actor_id>0),
        origin_token TEXT NOT NULL REFERENCES navigation_views(token) ON DELETE CASCADE,
        request_json TEXT NOT NULL CHECK(json_valid(request_json)),
        draft_json TEXT NOT NULL CHECK(json_valid(draft_json)),
        revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
        phase TEXT NOT NULL CHECK(phase IN ('title','url','preview','saved','cancelled')),
        expires_at INTEGER NOT NULL,
        saved_from_revision INTEGER,
        result_key TEXT,
        CHECK((phase='saved' AND result_key IS NOT NULL AND saved_from_revision>0) OR
              (phase<>'saved' AND result_key IS NULL AND saved_from_revision IS NULL))
    ) STRICT""",
    "CREATE INDEX telegram_proxy_form_expiry ON telegram_proxy_forms(phase,expires_at)",
)


async def find(
    connection: aiosqlite.Connection, identifier: str, actor: int, timestamp: int
) -> Form:
    positive(actor)
    if not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise EditUnavailable()
    async with connection.execute(
        "SELECT * FROM telegram_proxy_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('title','url','preview') AND expires_at>?))",
        (identifier, actor, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise EditUnavailable()
    return Form(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        Request.model_validate_json(row["request_json"]),
        row["revision"],
        row["phase"],
        Draft.model_validate_json(row["draft_json"]),
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
        row["result_key"],
    )


async def starting_value(connection: aiosqlite.Connection, request: Request) -> Draft:
    current = await store.require(connection, request.revision)
    if request.action == "add":
        return Draft()
    if request.action in GLOBAL_ACTIONS:
        return Draft(
            enabled=not current.settings.enabled
            if request.action == "global_enabled"
            else current.settings.enabled,
            audience=request.audience or current.settings.audience,
        )
    if request.target is None:
        raise EditUnavailable()
    item = store.selected(current, request.target)
    if request.action in {"up", "down"}:
        store.moved_identifiers(current, item.id, -1 if request.action == "up" else 1)
    return Draft(
        title=item.value.title,
        url=item.value.url,
        enabled=not item.value.enabled if request.action == "enabled" else item.value.enabled,
        mode=request.mode or item.value.mode,
    )


async def stage(connection: aiosqlite.Connection, form: Form, text: str) -> bool:
    if form.phase == "title":
        title = validate_button_label(text)
        draft = form.draft.model_copy(update={"title": title})
        phase = "url" if form.request.action == "add" else "preview"
    elif form.phase == "url":
        validate_displayed_url(text)
        draft, phase = form.draft.model_copy(update={"url": text}), "preview"
    else:
        raise EditUnavailable()
    await connection.execute(
        "UPDATE telegram_proxy_forms SET draft_json=?,phase=?,revision=revision+1 WHERE id=?",
        (draft.model_dump_json(), phase, form.id),
    )
    return phase in INPUT_PHASES


async def apply(connection: aiosqlite.Connection, form: Form, now: datetime) -> str:
    if form.phase != "preview":
        raise EditUnavailable()
    request, draft = form.request, form.draft
    if request.action in GLOBAL_ACTIONS:
        await store.configure(connection, draft.settings(), request.revision)
        result = "catalog"
    elif request.action == "add":
        result = str(await store.add(connection, draft.value(), request.revision, now))
    else:
        if request.target is None:
            raise EditUnavailable()
        result = str(request.target)
        await apply_existing(connection, form, now)
    await connection.execute(
        "UPDATE telegram_proxy_forms SET phase='saved',saved_from_revision=revision,"
        "revision=revision+1,result_key=? WHERE id=?",
        (result, form.id),
    )
    return result


async def apply_existing(connection: aiosqlite.Connection, form: Form, now: datetime) -> None:
    request = form.request
    if request.target is None:
        raise EditUnavailable()
    if request.action == "remove":
        await store.remove(connection, request.target, request.revision)
    elif request.action in {"up", "down"}:
        await store.move(
            connection, request.target, -1 if request.action == "up" else 1, request.revision
        )
    else:
        await store.edit(connection, request.target, form.draft.value(), request.revision, now)


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE telegram_proxy_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('title','url','preview')",
        (context.reference, context.actor_id),
    )
