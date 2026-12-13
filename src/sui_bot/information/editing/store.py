"""Staging and application participate in the common input transaction."""

import re

import aiosqlite

from sui_bot.content.urls import validate_button_url
from sui_bot.identifiers import positive
from sui_bot.information import store as information
from sui_bot.information.editing.models import LinkEditUnavailable, LinkForm, LinkRequest
from sui_bot.information.models import MAX_LINKS, InformationUnavailable, validate_link_label
from sui_bot.interaction.models import InputContext
from sui_bot.storage.timestamps import from_timestamp


async def find(
    connection: aiosqlite.Connection, form_id: str, actor_id: int, timestamp: int
) -> LinkForm:
    positive(actor_id)
    if not re.fullmatch(r"[0-9a-f]{32}", form_id):
        raise LinkEditUnavailable()
    async with connection.execute(
        "SELECT * FROM information_link_forms WHERE id=? AND actor_id=? AND "
        "(phase='saved' OR (phase IN ('label','url','preview') AND expires_at>?))",
        (form_id, actor_id, timestamp),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        raise LinkEditUnavailable()
    return LinkForm(
        row["id"],
        row["actor_id"],
        row["origin_token"],
        LinkRequest(action=row["action"], revision=row["base_revision"], target=row["target"]),
        row["revision"],
        row["phase"],
        row["label"],
        row["url"],
        bool(row["enabled"]),
        from_timestamp(row["expires_at"]),
        row["saved_from_revision"],
        row["result_key"],
    )


async def starting_value(
    connection: aiosqlite.Connection, request: LinkRequest
) -> tuple[str | None, str | None, bool]:
    current = await information.require_revision(connection, request.revision)
    if request.action == "create":
        if len(current.links) >= MAX_LINKS:
            raise InformationUnavailable()
        return None, None, True
    if request.target is None:
        raise LinkEditUnavailable()
    selected = information.selected(current, request.target)
    if request.action in {"up", "down"}:
        index = current.links.index(selected)
        target = index + (-1 if request.action == "up" else 1)
        if not 0 <= target < len(current.links):
            raise InformationUnavailable()
    value = selected.value
    return (
        value.label,
        value.url,
        not value.enabled if request.action == "visibility" else value.enabled,
    )


async def stage(connection: aiosqlite.Connection, form: LinkForm, text: str) -> bool:
    if form.phase == "label":
        label = validate_link_label(text)
        phase = "url" if form.request.action == "create" else "preview"
        await connection.execute(
            "UPDATE information_link_forms SET label=?,phase=?,revision=revision+1 WHERE id=?",
            (label, phase, form.id),
        )
        return phase == "url"
    if form.phase == "url":
        validate_button_url(text)
        await connection.execute(
            "UPDATE information_link_forms SET url=?,phase='preview',revision=revision+1 "
            "WHERE id=?",
            (text, form.id),
        )
        return False
    raise LinkEditUnavailable()


async def apply(connection: aiosqlite.Connection, form: LinkForm) -> str:
    if form.phase != "preview":
        raise LinkEditUnavailable()
    request = form.request
    if request.action == "create":
        result = await information.add(connection, form.value, expected_revision=request.revision)
    else:
        if request.target is None:
            raise LinkEditUnavailable()
        result = request.target
        if request.action == "remove":
            await information.remove(connection, result, expected_revision=request.revision)
        elif request.action in {"up", "down"}:
            await information.move(
                connection,
                result,
                -1 if request.action == "up" else 1,
                expected_revision=request.revision,
            )
        else:
            await information.edit(
                connection, result, form.value, expected_revision=request.revision
            )
    await connection.execute(
        "UPDATE information_link_forms SET phase='saved',saved_from_revision=revision,"
        "revision=revision+1,result_key=? WHERE id=?",
        (result, form.id),
    )
    return result


async def cancel_context(connection: aiosqlite.Connection, context: InputContext) -> None:
    await connection.execute(
        "UPDATE information_link_forms SET phase='cancelled',revision=revision+1 "
        "WHERE id=? AND actor_id=? AND phase IN ('label','url','preview')",
        (context.reference, context.actor_id),
    )
