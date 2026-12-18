"""Finish one explicit reply with its input receipt and presentation intent."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

import aiosqlite

from sui_bot.interaction.models import Change
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support import album_intake, posting, sources
from sui_bot.support.album_models import AlbumSource, ExistingTicket, NewTicket
from sui_bot.support.forms.models import Capture, Form, FormKind, FormPhase, FormUnavailable
from sui_bot.support.forms.store import cancel, find
from sui_bot.support.forms.subjects import subject
from sui_bot.support.media import stored_media
from sui_bot.support.models import Actor, Payload, Receipt, TicketRule
from sui_bot.support.receipts import telegram_source


async def capture(
    connection: aiosqlite.Connection,
    form: Form,
    actor: Actor,
    message_id: int,
    read: Callable[[], Payload],
    group_id: str | None,
    now: datetime,
) -> Change[Capture]:
    if message_id <= form.after_message_id:
        raise FormUnavailable()
    await connection.execute("SAVEPOINT support_form_capture")
    try:
        return await accept(connection, form, actor, message_id, read(), group_id, now)
    except ValueError:
        await connection.execute("ROLLBACK TO support_form_capture")
        return Change(Capture(form, invalid=True), True)
    except TicketRule as error:
        await connection.execute("ROLLBACK TO support_form_capture")
        await cancel(connection, form.id, actor.user_id)
        stopped = await find(connection, form.id, actor, now)
        return Change(Capture(stopped, rejection=error.code, retry_at=error.retry_at), None)
    finally:
        await connection.execute("RELEASE support_form_capture")


async def accept(
    connection: aiosqlite.Connection,
    form: Form,
    actor: Actor,
    message_id: int,
    payload: Payload,
    group_id: str | None,
    now: datetime,
) -> Change[Capture]:
    if form.phase == FormPhase.TOPIC:
        return await topic(connection, form, actor, message_id, payload, group_id, now)
    if form.kind == FormKind.NOTE and (group_id is not None or payload.content_type != "text"):
        raise ValueError("Internal notes require text")
    if form.kind == FormKind.CREATE and form.subject is None:
        title = await subject(connection, payload, album=group_id is not None)
        form = replace(form, subject=title)
        await connection.execute("UPDATE support_forms SET subject=? WHERE id=?", (title, form.id))
    receipt = await submit(connection, form, actor, message_id, payload, group_id, now)
    await sources.remember(connection, form.id, actor.user_id, message_id)
    await connection.execute(
        "UPDATE support_forms SET phase='saved',ticket_id=?,result_message_id=?,"
        "submitted_message_id=? WHERE id=?",
        (receipt.ticket_id, receipt.message_id, message_id, form.id),
    )
    await connection.execute(
        "INSERT INTO support_presentation_intents(form_id,created_at) VALUES(?,?)",
        (form.id, to_timestamp(now)),
    )
    saved = await find(connection, form.id, actor, now)
    return Change(Capture(saved, receipt), None)


async def topic(
    connection: aiosqlite.Connection,
    form: Form,
    actor: Actor,
    message_id: int,
    payload: Payload,
    group_id: str | None,
    now: datetime,
) -> Change[Capture]:
    if group_id is not None or payload.content_type != "text":
        raise ValueError("A support topic requires text")
    await connection.execute(
        "UPDATE support_forms SET subject=?,phase='message',after_message_id=? WHERE id=?",
        (payload.body.text, message_id, form.id),
    )
    await sources.remember(connection, form.id, actor.user_id, message_id, topic=payload.body.text)
    return Change(Capture(await find(connection, form.id, actor, now)), True)


async def submit(
    connection: aiosqlite.Connection,
    form: Form,
    actor: Actor,
    message_id: int,
    payload: Payload,
    group_id: str | None,
    now: datetime,
) -> Receipt:
    if group_id is not None:
        if payload.content_type not in {"photo", "document", "video", "audio"}:
            raise ValueError("Unsupported support album element")
        attachment = stored_media(
            payload.content_type,
            payload.body,
            payload.file_id,
            payload.file_name,
            payload.mime_type,
        )[0]
        target = (
            NewTicket(form.subject or "", form.username)
            if form.kind == FormKind.CREATE
            else ExistingTicket(required_ticket(form))
        )
        return await album_intake.begin(
            connection,
            actor,
            AlbumSource(actor.user_id, group_id, message_id),
            attachment,
            target,
            now,
        )
    key = telegram_source(actor.user_id, message_id)
    if form.kind == FormKind.CREATE:
        return await posting.create(
            connection, actor, form.subject or "", payload, key, form.username, now
        )
    return await posting.reply(
        connection,
        actor,
        required_ticket(form),
        payload,
        key,
        form.kind == FormKind.NOTE,
        now,
    )


def required_ticket(form: Form) -> int:
    if form.ticket_id is None:
        raise FormUnavailable()
    return form.ticket_id
