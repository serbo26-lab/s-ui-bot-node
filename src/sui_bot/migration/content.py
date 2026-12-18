"""Preserve original IDs and native formatting without creating delivery requests."""

import json

import aiosqlite

from sui_bot.content.codec import decode_text, encode_entities
from sui_bot.content.templates import TEMPLATES
from sui_bot.external_sources.models import require_capacity
from sui_bot.faq.validation import validate_route, validate_title, validate_url
from sui_bot.migration.business import stamp
from sui_bot.migration.exchange import Message, Package, Ticket
from sui_bot.support.media import group_snapshot, stored_media
from sui_bot.support.models import Payload


async def interface(conn: aiosqlite.Connection, data: Package) -> None:
    slots = {slot.key: slot for slot in data.copy_slots}
    if len(slots) != len(data.copy_slots):
        raise ValueError("Repeated content key")
    if any(
        slot.deleted and slot.key in {"faq.root.title", "faq.root.body"} for slot in data.copy_slots
    ):
        raise ValueError("FAQ root cannot be deleted")
    for slot in data.copy_slots:
        value = slot.rich()
        template = TEMPLATES.get(slot.key)
        if template and not slot.deleted and value.text:
            template.validate(value)
        await conn.execute(
            "INSERT INTO content(key,text,entities_json,revision,deleted) VALUES(?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET text=excluded.text,"
            "entities_json=excluded.entities_json,"
            "revision=excluded.revision,deleted=excluded.deleted "
            "WHERE content.key IN ('faq.root.title','faq.root.body') AND content.revision=1",
            (slot.key, value.text, encode_entities(value), slot.revision, slot.deleted),
        )
    await faq(conn, data)


async def faq(conn: aiosqlite.Connection, data: Package) -> None:
    slots = {slot.key: slot for slot in data.copy_slots}
    for index, node in enumerate(data.questions):
        if node.updated < node.created:
            raise ValueError("FAQ dates conflict")
        if node.id == 0:
            if (
                index
                or node.parent is not None
                or not node.enabled
                or node.url
                or node.title_key != "faq.root.title"
                or node.body_key != "faq.root.body"
            ):
                raise ValueError("Invalid FAQ root")
            await conn.execute(
                "UPDATE faq_entries SET created_at=?,updated_at=? WHERE id=0",
                (stamp(node.created), stamp(node.updated)),
            )
            continue
        if slots[node.title_key].deleted or slots[node.body_key].deleted:
            raise ValueError("Deleted FAQ node content")
        validate_title(slots[node.title_key].text)
        if node.url is not None:
            validate_url(node.url)
        await conn.execute(
            "INSERT INTO faq_entries VALUES(?,?,?,?,?,?,?,?,?)",
            (
                node.id,
                node.parent,
                node.title_key,
                node.body_key,
                node.url,
                int(node.enabled),
                index,
                stamp(node.created),
                stamp(node.updated),
            ),
        )
    await pages_and_links(conn, data)


async def pages_and_links(conn: aiosqlite.Connection, data: Package) -> None:
    pages = {node.id for node in data.questions if node.url is None}
    if set(data.instruction_pages) - pages:
        raise ValueError("Unknown instruction page")
    await conn.executemany(
        "INSERT INTO subscription_instructions VALUES(?,?)",
        [(page, position) for position, page in enumerate(data.instruction_pages)],
    )
    for route, entry in data.routes.items():
        validate_route(route)
        await conn.execute("INSERT INTO faq_routes VALUES(?,?)", (route, entry))
    await conn.execute(
        "UPDATE information_settings SET enabled=?,feedback_enabled=?",
        (data.information.enabled, data.information.feedback_enabled),
    )
    for index, link in enumerate(data.information_links):
        await conn.execute(
            "INSERT INTO information_links VALUES(?,?,?,?,?)",
            (link.id, link.value.label, link.value.url, link.value.enabled, index),
        )


async def support(conn: aiosqlite.Connection, data: Package) -> None:
    people = {u.identity.telegram_id for u in data.customers}
    for t in data.tickets:
        if t.customer not in people or t.created > t.updated:
            raise ValueError("Unsupported ticket origin")
        await conn.execute(
            "INSERT INTO support_tickets VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                t.id,
                t.customer,
                t.username,
                t.status,
                t.waiting_for,
                t.subject,
                stamp(t.created),
                stamp(t.updated),
                stamp(t.closed),
                stamp(t.reopened),
                stamp(t.replied),
                1,
            ),
        )
        await messages(conn, t, data)


async def messages(conn: aiosqlite.Connection, t: Ticket, data: Package) -> None:
    for msg in t.messages:
        if (
            (msg.role == "user" and msg.sender != t.customer)
            or msg.at < t.created
            or msg.at > t.updated
        ):
            raise ValueError("Unmatched support message")
        value = imported_payload(msg)
        if msg.kind != "text":
            if not data.media_bot_id:
                raise ValueError("Missing media provenance")
            stored_media(msg.kind, value.body, value.file_id, value.file_name, value.mime_type)
        await conn.execute(
            "INSERT INTO support_messages VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                msg.id,
                t.id,
                msg.sender,
                msg.role,
                value.body.text,
                encode_entities(value.body),
                msg.role == "note",
                msg.kind,
                value.file_id,
                value.file_name,
                value.mime_type,
                stamp(msg.at),
                1,
            ),
        )


def imported_payload(msg: Message) -> Payload:
    body = decode_text(msg.text, json.dumps(msg.entities))
    if msg.album:
        if msg.kind != "album" or msg.file_id is not None:
            raise ValueError("An imported album has conflicting media references")
        return group_snapshot(tuple(part.part(body) for part in msg.album))
    return Payload(body, msg.kind, msg.file_id, msg.file_name, msg.mime_type)


async def sources(conn: aiosqlite.Connection, data: Package) -> None:
    await conn.execute("UPDATE telegram_proxy_settings SET audience=?", (data.proxy_audience,))
    for index, proxy in enumerate(data.proxies):
        if proxy.created > proxy.updated:
            raise ValueError("Invalid proxy dates")
        value = proxy.value
        await conn.execute(
            "INSERT INTO telegram_proxies VALUES(?,?,?,?,?,?,?,?)",
            (
                proxy.id,
                value.title,
                value.url,
                value.enabled,
                value.mode,
                index,
                stamp(proxy.created),
                stamp(proxy.updated),
            ),
        )
    require_capacity(tuple(s.value for s in data.sources))
    known = {plan.key for plan in data.plans}
    for source in data.sources:
        if set(source.value.assignment.offer_keys) - known or source.created > source.updated:
            raise ValueError("Unmatched source assignment")
        await conn.execute(
            "INSERT INTO external_sources VALUES(?,1,?,0,?,?,?,?)",
            (
                source.id,
                source.value.model_dump_json(),
                stamp(source.checked_at),
                source.check_ok,
                stamp(source.created),
                stamp(source.updated),
            ),
        )
