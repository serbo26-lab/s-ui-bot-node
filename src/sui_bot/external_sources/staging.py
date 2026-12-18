"""Small phase transitions retain draft data without publishing catalog changes."""

from datetime import datetime

import aiosqlite
from pydantic import TypeAdapter

from sui_bot.catalog.models import CatalogKey
from sui_bot.external_sources import form_store
from sui_bot.external_sources.edit_models import EditUnavailable, Form
from sui_bot.external_sources.models import (
    Assignment,
    Definition,
    Delivery,
    SourceInput,
    source_name,
)

KEY = TypeAdapter(CatalogKey)


async def text(connection: aiosqlite.Connection, form: Form, value: str) -> Form:
    if form.phase != "name":
        raise EditUnavailable()
    name = source_name(value)
    draft = form.draft.model_copy(update={"name": name})
    phase = "payload"
    if form.request.action == "name":
        draft = draft.model_copy(
            update={"value": draft.definition().model_copy(update={"name": name})}
        )
        phase = "preview"
    return await form_store.stage(connection, form, draft, phase)


async def prepared(
    connection: aiosqlite.Connection, form: Form, value: SourceInput, checked_at: datetime
) -> Form:
    definition = Definition(**value.model_dump())
    if form.draft.value is not None:
        definition = definition.model_copy(
            update={"enabled": form.draft.value.enabled, "assignment": form.draft.value.assignment}
        )
    draft = form.draft.model_copy(update={"value": definition, "checked_at": checked_at})
    return await form_store.stage(connection, form, draft, "preview")


async def toggle_offer(
    connection: aiosqlite.Connection, assignment: Assignment, key: str
) -> Assignment:
    selected = KEY.validate_python(key)
    keys = assignment.offer_keys
    if selected in keys:
        keys = tuple(item for item in keys if item != selected)
    else:
        async with connection.execute(
            "SELECT key FROM catalog_offers WHERE key=?", (selected,)
        ) as cursor:
            if await cursor.fetchone() is None:
                raise EditUnavailable()
        keys = (*keys, selected)
    return Assignment(trial=assignment.trial, offer_keys=keys)


async def choose(
    connection: aiosqlite.Connection, form: Form, command: str, key: str | None
) -> Form:
    if form.phase == "delivery" and command in {"links", "sub"}:
        draft = form.draft.model_copy(update={"delivery": Delivery(command), "checked_at": None})
        phase = "name" if form.request.action == "add" else "payload"
        return await form_store.stage(connection, form, draft, phase)
    if form.phase != "assignment":
        raise EditUnavailable()
    if command == "review":
        return await form_store.stage(connection, form, form.draft, "preview")
    value = form.draft.definition()
    assignment = value.assignment
    if command == "trial":
        assignment = assignment.model_copy(update={"trial": not assignment.trial})
    elif command == "offer" and key is not None:
        assignment = await toggle_offer(connection, assignment, key)
    else:
        raise EditUnavailable()
    draft = form.draft.model_copy(
        update={"value": value.model_copy(update={"assignment": assignment})}
    )
    return await form_store.stage(connection, form, draft, "assignment")
