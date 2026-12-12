"""Atomic ticket rules, private history and durable notification intent."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.models import EditKind
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.models import EntryDraft
from sui_bot.faq.repository import FaqRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Actor, Payload, TicketConflict, TicketRule, TicketUnavailable
from sui_bot.support.repository import SupportRepository

NOW = datetime(2026, 12, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)
CUSTOMER = Actor(100)
ADMIN = Actor(200, administrator=True)
OTHER = Actor(300)
TEXT = Payload(RichText("🌐 Help", (Entity("bold", 3, 4),)))


@pytest.fixture
async def support(tmp_path: Path) -> SupportRepository:
    database = Database(tmp_path / "support.sqlite")
    await migrate(database)
    return SupportRepository(database)


async def create(support, *, actor=CUSTOMER, key="message-one", now=NOW, payload=TEXT):
    return await support.create(actor, "Connection", payload, source_key=key, now=now)


async def counts(support):
    async with support.database.connect() as connection:
        values = []
        for table in (
            "support_tickets",
            "support_messages",
            "support_inputs",
            "support_delivery_intents",
        ):
            async with connection.execute("SELECT COUNT(*) FROM " + table) as cursor:
                values.append((await cursor.fetchone())[0])
    return tuple(values)


async def test_creation_commits_ticket_formatted_message_and_delivery_intent_together(support):
    receipt = await create(support)
    ticket = await support.get(CUSTOMER, receipt.ticket_id)
    assert ticket.user_id == 100
    assert ticket.status == "open"
    assert ticket.waiting_for == "admin"
    assert ticket.closed_at is None
    assert ticket.created_at == NOW
    assert ticket.revision == 1
    assert not receipt.replayed
    history = await support.history(CUSTOMER, ticket.id)
    assert history[0].body == TEXT.body
    assert history[0].sender_role == "user"
    assert await counts(support) == (1, 1, 1, 1)


async def test_concurrent_duplicate_first_message_returns_one_result_even_after_restart_and_close(
    support,
):
    results = await asyncio.gather(*(create(support) for _ in range(8)))
    assert sum(not receipt.replayed for receipt in results) == 1
    assert len({receipt.ticket_id for receipt in results}) == 1
    assert len({receipt.message_id for receipt in results}) == 1
    await support.close(CUSTOMER, results[0].ticket_id, expected_revision=1, now=NOW)
    reopened = SupportRepository(Database(support.database.path))
    receipt = await create(reopened, now=NOW + HOUR)
    assert receipt.replayed
    assert await counts(support) == (1, 1, 1, 1)


async def test_changed_source_payload_conflicts_without_overwriting_saved_message(support):
    receipt = await create(support)
    changed = Payload(RichText("Changed"))
    with pytest.raises(TicketConflict):
        await create(support, payload=changed)
    assert (await support.history(CUSTOMER, receipt.ticket_id))[0].body == TEXT.body
    assert await counts(support) == (1, 1, 1, 1)


async def test_distinct_parallel_creations_enforce_one_active_ticket(support):
    results = await asyncio.gather(
        *(create(support, key=f"source-{index}") for index in range(8)), return_exceptions=True
    )
    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert (
        sum(isinstance(result, TicketRule) and result.code == "active_ticket" for result in results)
        == 7
    )
    assert await counts(support) == (1, 1, 1, 1)


async def test_new_ticket_cooldown_is_checked_at_commit_and_accepts_exact_hour_boundary(support):
    receipt = await create(support)
    await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    too_early = NOW + HOUR - timedelta(microseconds=1)
    with pytest.raises(TicketRule) as failure:
        await create(support, key="next", now=too_early)
    assert failure.value.code == "creation_cooldown"
    assert failure.value.retry_at == NOW + HOUR
    await create(support, key="next", now=NOW + HOUR)
    assert await counts(support) == (2, 2, 2, 2)


async def test_foreign_actor_cannot_read_reply_close_or_reopen_a_ticket(support):
    receipt = await create(support)
    for read in (support.get, support.history):
        with pytest.raises(TicketUnavailable):
            await read(OTHER, receipt.ticket_id)
    with pytest.raises(TicketUnavailable):
        await support.reply(OTHER, receipt.ticket_id, TEXT, source_key="foreign", now=NOW)
    with pytest.raises(TicketUnavailable):
        await support.close(OTHER, receipt.ticket_id, expected_revision=1, now=NOW)
    with pytest.raises(TicketUnavailable):
        await support.reopen(OTHER, receipt.ticket_id, expected_revision=1, now=NOW)
    assert (await support.get(ADMIN, receipt.ticket_id)).id == receipt.ticket_id
    assert await counts(support) == (1, 1, 1, 1)


async def test_public_replies_change_waiting_state_and_owner_reply_cancels_deadline(support):
    receipt = await create(support)
    replied_at = NOW + timedelta(minutes=5)
    result = await support.reply(
        ADMIN, receipt.ticket_id, TEXT, source_key="admin-reply", now=replied_at
    )
    waiting = await support.get(CUSTOMER, receipt.ticket_id)
    assert waiting.status == "answered"
    assert waiting.waiting_for == "user"
    assert waiting.last_admin_reply_at == replied_at
    assert not result.replayed
    await support.reply(CUSTOMER, receipt.ticket_id, TEXT, source_key="user-reply", now=replied_at)
    current = await support.get(CUSTOMER, receipt.ticket_id)
    assert current.status == "open"
    assert current.last_admin_reply_at is None
    assert await support.auto_close(now=NOW + timedelta(days=10)) == ()
    assert await counts(support) == (1, 3, 3, 3)


async def test_internal_note_is_private_does_not_notify_or_extend_reply_deadline(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    before = await support.get(CUSTOMER, receipt.ticket_id)
    await support.reply(
        ADMIN, receipt.ticket_id, TEXT, source_key="note", note=True, now=NOW + HOUR
    )
    after = await support.get(CUSTOMER, receipt.ticket_id)
    assert after.status == before.status
    assert after.updated_at == before.updated_at
    assert after.last_admin_reply_at == before.last_admin_reply_at
    assert after.revision == before.revision + 1
    assert len(await support.history(CUSTOMER, receipt.ticket_id)) == 2
    assert len(await support.history(ADMIN, receipt.ticket_id)) == 3
    assert await counts(support) == (1, 3, 3, 2)


async def test_closed_reply_cannot_reopen_and_admin_note_remains_allowed(support):
    receipt = await create(support)
    await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    for actor in (CUSTOMER, ADMIN):
        with pytest.raises(TicketRule) as failure:
            await support.reply(actor, receipt.ticket_id, TEXT, source_key="late", now=NOW + HOUR)
        assert failure.value.code == "ticket_closed"
    await support.reply(
        ADMIN, receipt.ticket_id, TEXT, source_key="note", note=True, now=NOW + HOUR
    )
    assert (await support.get(CUSTOMER, receipt.ticket_id)).status == "closed"
    assert len(await support.history(CUSTOMER, receipt.ticket_id)) == 1
    assert await counts(support) == (1, 2, 2, 1)


async def test_repeated_public_reply_replays_after_close_without_new_messages(support):
    receipt = await create(support)
    reply = await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    await support.close(CUSTOMER, receipt.ticket_id, expected_revision=2, now=NOW)
    repeated = await support.reply(
        ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW + HOUR
    )
    assert repeated.message_id == reply.message_id
    assert repeated.replayed
    assert (await support.get(CUSTOMER, receipt.ticket_id)).status == "closed"
    assert await counts(support) == (1, 2, 2, 2)


async def test_explicit_reopen_cooldown_and_admin_exception(support):
    receipt = await create(support)
    closed = await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    current = await support.reopen(CUSTOMER, closed.id, expected_revision=closed.revision, now=NOW)
    assert current.closed_at is None
    assert current.last_user_reopen_at == NOW
    closed = await support.close(CUSTOMER, current.id, expected_revision=current.revision, now=NOW)
    with pytest.raises(TicketRule) as failure:
        await support.reopen(CUSTOMER, closed.id, expected_revision=closed.revision, now=NOW)
    assert failure.value.code == "reopen_cooldown"
    assert failure.value.retry_at == NOW + HOUR
    opened = await support.reopen(ADMIN, closed.id, expected_revision=closed.revision, now=NOW)
    assert opened.last_user_reopen_at == NOW
    closed = await support.close(ADMIN, opened.id, expected_revision=opened.revision, now=NOW)
    opened = await support.reopen(
        CUSTOMER, closed.id, expected_revision=closed.revision, now=NOW + HOUR
    )
    assert opened.status == "open"


async def test_reopening_an_old_ticket_cannot_bypass_another_active_ticket(support):
    old = await create(support)
    closed = await support.close(CUSTOMER, old.ticket_id, expected_revision=1, now=NOW)
    await create(support, key="second-ticket", now=NOW + HOUR)
    for actor in (CUSTOMER, ADMIN):
        with pytest.raises(TicketRule) as failure:
            await support.reopen(
                actor, closed.id, expected_revision=closed.revision, now=NOW + HOUR
            )
        assert failure.value.code == "active_ticket"


async def test_stale_close_does_not_hide_a_new_public_answer(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    with pytest.raises(TicketConflict):
        await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    assert (await support.get(CUSTOMER, receipt.ticket_id)).status == "answered"


async def test_autoclose_only_after_48_hours_and_not_after_notes_or_open_waiting(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    await support.reply(
        ADMIN, receipt.ticket_id, TEXT, source_key="note", note=True, now=NOW + HOUR
    )
    deadline = NOW + timedelta(hours=48)
    assert await support.auto_close(now=deadline - timedelta(microseconds=1)) == ()
    assert await support.auto_close(now=deadline) == (receipt.ticket_id,)
    assert await support.auto_close(now=deadline + HOUR) == ()
    current = await support.get(CUSTOMER, receipt.ticket_id)
    assert current.closed_at == deadline
    history = await support.history(CUSTOMER, receipt.ticket_id)
    assert history[-1].sender_role == "system"
    assert history[-1].body.text == "support.event.auto_closed"
    assert history[-1].created_at == deadline
    assert await counts(support) == (1, 4, 3, 3)


async def test_latest_public_admin_answer_restarts_48_hour_deadline(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="first", now=NOW)
    another_admin = Actor(400, administrator=True)
    await support.reply(another_admin, receipt.ticket_id, TEXT, source_key="second", now=NOW + HOUR)
    assert await support.auto_close(now=NOW + timedelta(hours=48)) == ()
    assert await support.auto_close(now=NOW + timedelta(hours=49)) == (receipt.ticket_id,)


async def test_reply_and_autoclose_are_serialized_without_closed_replies_or_lost_saved_messages(
    support,
):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    now = NOW + timedelta(hours=48)
    results = await asyncio.gather(
        support.reply(CUSTOMER, receipt.ticket_id, TEXT, source_key="reply-at-deadline", now=now),
        support.auto_close(now=now),
        return_exceptions=True,
    )
    current = await support.get(CUSTOMER, receipt.ticket_id)
    if isinstance(results[0], TicketRule):
        assert results[0].code == "ticket_closed"
        assert results[1] == (receipt.ticket_id,)
        assert current.status == "closed"
    else:
        assert not isinstance(results[0], Exception)
        assert results[1] == ()
        assert current.status == "open"
        assert (await support.history(CUSTOMER, receipt.ticket_id))[-1].sender_role == "user"


async def test_failure_to_persist_delivery_intent_rolls_back_ticket_message_and_receipt(support):
    async with support.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_intent BEFORE INSERT ON support_delivery_intents "
            "BEGIN SELECT RAISE(ABORT,'simulated intent failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await create(support)
    assert await counts(support) == (0, 0, 0, 0)
    async with support.database.transaction() as connection:
        await connection.execute("DROP TRIGGER fail_intent")
    assert not (await create(support)).replayed
    assert await counts(support) == (1, 1, 1, 1)


@pytest.mark.parametrize("kind", ["photo", "document", "video", "audio", "voice", "album"])
async def test_attachment_metadata_and_caption_entities_round_trip_without_file_download(
    support, kind
):
    reference = "telegram-reference"
    if kind == "album":
        reference = json.dumps(
            [
                {"type": "photo", "file_id": "first-reference"},
                {"type": "photo", "file_id": "second-reference"},
            ]
        )
    attachment = Payload(TEXT.body, kind, reference, "name", "type/example")
    receipt = await create(support, payload=attachment)
    item = (await support.history(CUSTOMER, receipt.ticket_id))[0]
    assert item.content_type == kind
    assert item.file_id == attachment.file_id
    assert item.file_name == attachment.file_name
    assert item.mime_type == attachment.mime_type
    assert item.body == TEXT.body


async def test_history_is_owner_checked_chronological_and_paginates_beyond_first_twelve(support):
    receipt = await create(support)
    for index in range(25):
        await support.reply(CUSTOMER, receipt.ticket_id, TEXT, source_key=f"reply-{index}", now=NOW)
    first = await support.history(CUSTOMER, receipt.ticket_id)
    second = await support.history(CUSTOMER, receipt.ticket_id, before=first[0].id)
    final = await support.history(CUSTOMER, receipt.ticket_id, before=second[0].id)
    identifiers = [item.id for item in final + second + first]
    assert len(identifiers) == 26
    assert identifiers == sorted(set(identifiers))


async def test_schema_five_upgrade_retains_faq_content_and_initializes_empty_support(tmp_path):
    database = Database(tmp_path / "upgrade.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:5]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    faq = FaqRepository(database)
    entry = await faq.create(0, EntryDraft("Existing FAQ", TEXT.body), expected_revision=1, now=NOW)
    draft = await FaqEdits(database).begin(100, EditKind.ROOT, expected_revision=2, now=NOW)
    await migrate(database)
    await migrate(database)
    support = SupportRepository(database)
    assert await counts(support) == (0, 0, 0, 0)
    assert await faq.get(entry.id) == entry
    assert await FaqEdits(database).get(draft.id, 100, now=NOW) == draft


async def test_note_requires_admin_role_and_text_and_cannot_be_forged_by_a_customer(support):
    receipt = await create(support)
    photo = Payload(RichText(""), "photo", "reference")
    for actor, payload in ((CUSTOMER, TEXT), (ADMIN, photo)):
        with pytest.raises(TicketRule) as failure:
            await support.reply(
                actor, receipt.ticket_id, payload, source_key="note", note=True, now=NOW
            )
        assert failure.value.code == "note_not_allowed"
    with pytest.raises(ValueError):
        await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="note", note=1, now=NOW)
    assert await counts(support) == (1, 1, 1, 1)


async def test_saved_admin_message_is_not_accessible_when_actor_loses_admin_role(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    revoked = Actor(ADMIN.user_id)
    with pytest.raises(TicketUnavailable):
        await support.reply(revoked, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    assert await counts(support) == (1, 2, 2, 2)


async def test_administrator_using_own_customer_ticket_keeps_user_message_semantics(support):
    owner = Actor(100, administrator=True)
    receipt = await create(support, actor=owner)
    repeated = await create(support, actor=CUSTOMER)
    assert repeated.replayed
    await support.reply(owner, receipt.ticket_id, TEXT, source_key="own-public-reply", now=NOW)
    assert (await support.get(owner, receipt.ticket_id)).waiting_for == "admin"
    assert (await support.history(owner, receipt.ticket_id))[-1].sender_role == "user"


async def test_competing_explicit_reopen_and_new_creation_leave_one_active_ticket(support):
    receipt = await create(support)
    closed = await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    results = await asyncio.gather(
        support.reopen(CUSTOMER, closed.id, expected_revision=closed.revision, now=NOW + HOUR),
        create(support, key="another-ticket", now=NOW + HOUR),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert sum(isinstance(result, TicketRule) for result in results) == 1
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM support_tickets WHERE status<>'closed'") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 1


async def test_auto_close_intent_is_owner_only_and_original_creation_notifies_admins(support):
    receipt = await create(support)
    await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key="answer", now=NOW)
    await support.auto_close(now=NOW + timedelta(hours=48))
    async with (
        support.database.connect() as connection,
        connection.execute(
            "SELECT audience,kind FROM support_delivery_intents ORDER BY id"
        ) as cursor,
    ):
        intents = [tuple(row) for row in await cursor.fetchall()]
    assert intents == [("administrators", "message"), ("owner", "message"), ("owner", "auto_close")]


async def test_auto_close_batch_is_bounded_and_continuation_does_not_duplicate_system_messages(
    support,
):
    identifiers = []
    for index in range(3):
        receipt = await create(support, actor=Actor(500 + index))
        identifiers.append(receipt.ticket_id)
        await support.reply(ADMIN, receipt.ticket_id, TEXT, source_key=f"answer-{index}", now=NOW)
    now = NOW + timedelta(hours=48)
    assert await support.auto_close(now=now, limit=2) == tuple(identifiers[:2])
    assert await support.auto_close(now=now, limit=2) == tuple(identifiers[2:])
    assert await support.auto_close(now=now, limit=2) == ()
    assert await counts(support) == (3, 9, 6, 9)


async def test_invalid_or_repeated_lifecycle_actions_do_not_add_events(support):
    receipt = await create(support)
    with pytest.raises(TicketRule) as failure:
        await support.reopen(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    assert failure.value.code == "ticket_not_closed"
    closed = await support.close(CUSTOMER, receipt.ticket_id, expected_revision=1, now=NOW)
    with pytest.raises(TicketRule):
        await support.close(CUSTOMER, closed.id, expected_revision=closed.revision, now=NOW)
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT kind FROM support_events ORDER BY id") as cursor,
    ):
        kinds = [row[0] for row in await cursor.fetchall()]
    assert kinds == ["created", "closed_by_user"]


@pytest.mark.parametrize("value", [0, -1, True, 2**63])
def test_actor_identifiers_require_positive_signed_64_bit_values(value):
    with pytest.raises(ValueError):
        Actor(value)


def test_role_and_payload_validation_do_not_infer_missing_content():
    with pytest.raises(ValueError):
        Actor(100, administrator=1)
    blank = RichText("")
    with pytest.raises(ValueError):
        Payload(blank)
    with pytest.raises(ValueError):
        Payload(blank, "photo")
    with pytest.raises(ValueError):
        Payload(blank, "text", "reference")
    with pytest.raises(ValueError):
        Payload(blank, "unsupported")


@pytest.mark.parametrize("key", ["", "x" * 257, "line\nbreak"])
async def test_invalid_source_keys_never_create_a_ticket(support, key):
    with pytest.raises(ValueError):
        await create(support, key=key)
    assert await counts(support) == (0, 0, 0, 0)


@pytest.mark.parametrize("limit", [0, 129, True])
async def test_invalid_closure_batch_is_rejected(support, limit):
    with pytest.raises(ValueError):
        await support.auto_close(now=NOW, limit=limit)


@pytest.mark.parametrize("limit,before", [(0, None), (13, None), (True, None), (12, 0)])
async def test_history_limits_and_positions_are_explicit(support, limit, before):
    receipt = await create(support)
    with pytest.raises(ValueError):
        await support.history(CUSTOMER, receipt.ticket_id, limit=limit, before=before)


async def test_nullable_historical_subject_and_close_time_are_not_fabricated(support):
    timestamp = to_timestamp(NOW)
    async with support.database.transaction() as connection:
        cursor = await connection.execute(
            "INSERT INTO support_tickets(user_id,status,waiting_for,created_at,updated_at) "
            "VALUES(?,'closed','closed',?,?)",
            (CUSTOMER.user_id, timestamp, timestamp),
        )
        identifier = cursor.lastrowid
    ticket = await support.get(CUSTOMER, identifier)
    assert ticket.status == "closed"
    assert ticket.subject is None
    assert ticket.closed_at is None


async def test_delivery_intent_cannot_point_to_a_message_from_another_ticket(support):
    first = await create(support)
    second = await create(support, actor=OTHER)
    timestamp = to_timestamp(NOW)
    async with support.database.transaction() as connection:
        with pytest.raises(sqlite3.IntegrityError):
            await connection.execute(
                "INSERT INTO support_delivery_intents(ticket_id,message_id,audience,kind,"
                "created_at) "
                "VALUES(?,?,'owner','message',?)",
                (second.ticket_id, first.message_id, timestamp),
            )
