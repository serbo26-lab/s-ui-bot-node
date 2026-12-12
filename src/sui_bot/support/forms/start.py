"""Check initial eligibility without creating an empty ticket or receipt."""

from datetime import datetime, timedelta
from uuid import uuid4

import aiosqlite

from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.forms.models import Form, FormKind, FormPhase
from sui_bot.support.forms.store import find
from sui_bot.support.models import Actor, TicketRule
from sui_bot.support.posting import creation_allowed
from sui_bot.support.queries import ticket


async def begin(
    connection: aiosqlite.Connection,
    actor: Actor,
    kind: FormKind,
    *,
    ticket_id: int | None,
    username: str | None,
    origin_token: str,
    after_message_id: int,
    now: datetime,
) -> Form:
    if not isinstance(kind, FormKind):
        raise ValueError("An explicit support input kind is required")
    if not origin_token or len(origin_token) > 128:
        raise ValueError("Invalid support input origin reference")
    if type(after_message_id) is not int or after_message_id < 0:
        raise ValueError("Invalid support input message boundary")
    requires_admin = await eligibility(connection, actor, kind, ticket_id, now)
    phase = FormPhase.TOPIC if kind == FormKind.CREATE else FormPhase.MESSAGE
    form_id = uuid4().hex
    await connection.execute(
        "INSERT INTO support_forms(id,actor_id,kind,phase,requires_admin,ticket_id,username,"
        "origin_token,after_message_id,created_at,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            form_id,
            actor.user_id,
            kind,
            phase,
            requires_admin,
            ticket_id,
            username,
            origin_token,
            after_message_id,
            to_timestamp(now),
            to_timestamp(now + timedelta(hours=1)),
        ),
    )
    return await find(connection, form_id, actor, now)


async def eligibility(
    connection: aiosqlite.Connection,
    actor: Actor,
    kind: FormKind,
    ticket_id: int | None,
    now: datetime,
) -> bool:
    if kind == FormKind.CREATE:
        if ticket_id is not None:
            raise ValueError("New support input must not target an existing ticket")
        await creation_allowed(connection, actor.user_id, now)
        return False
    if ticket_id is None:
        raise ValueError("A support reply requires a ticket")
    current = await ticket(connection, actor, ticket_id)
    if kind == FormKind.NOTE and not actor.administrator:
        raise TicketRule("note_not_allowed")
    if kind == FormKind.REPLY and current.status == "closed":
        raise TicketRule("ticket_closed")
    return kind == FormKind.NOTE or current.user_id != actor.user_id
