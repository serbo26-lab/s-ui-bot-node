"""Restart-safe album intake, late files and exact rendered-version receipts."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.interaction import FEATURE, FaqInputs, cancel_context
from sui_bot.faq.editing.models import EditField, EditKind
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.album_models import AlbumSource, ExistingTicket, NewTicket
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.media import stored_media
from sui_bot.support.models import (
    Actor,
    Displayed,
    Payload,
    TicketConflict,
    TicketRule,
    TicketUnavailable,
)
from sui_bot.support.repository import SupportRepository

NOW = datetime(2026, 12, 12, tzinfo=UTC)
OWNER, OTHER, ADMIN = Actor(100), Actor(200), Actor(900, True)
TARGET = NewTicket("Connection", "Example")
TEXT = Payload(RichText("Public reply"))


def source(identifier=10, *, actor=OWNER, group="group-one"):
    return AlbumSource(actor.user_id, group, identifier)


def part(identifier=10, *, kind="photo", caption=None):
    body = caption if caption is not None else RichText(f"Caption {identifier}")
    return Attachment(kind, f"synthetic-file-{identifier}", body, "fixture.dat", "fixture/type")


@pytest.fixture
async def store(tmp_path):
    database = Database(tmp_path / "albums.sqlite")
    await migrate(database)
    return SupportRepository(database), SupportAlbums(database)


async def begin(albums, *, actor=OWNER, target=TARGET, identifier=10, attachment=None):
    return await albums.begin(
        actor, source(identifier, actor=actor), attachment or part(identifier), target, now=NOW
    )


async def rows(support, table):
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT * FROM " + table) as cursor,
    ):
        return [dict(row) for row in await cursor.fetchall()]


async def test_first_part_is_durable_without_waiting_for_a_timer_or_another_file(store):
    support, albums = store
    receipt = await begin(albums)
    history = await support.history(ADMIN, receipt.ticket_id)
    assert len(history) == 1
    assert history[0].content_revision == 1
    assert history[0].body == part().caption
    assert stored_media("album", history[0].body, history[0].file_id) == [part()]
    assert len(await rows(support, "support_delivery_intents")) == 1
    assert await albums.source_ids(OWNER, receipt.ticket_id, Displayed(receipt.message_id, 1)) == (
        10,
    )


async def test_late_parts_after_restart_preserve_source_order_captions_and_metadata(store):
    support, albums = store
    caption = RichText("🌐 Link", (Entity("text_link", 3, 4, {"url": "https://example.test/"}),))
    receipt = await begin(albums, identifier=20, attachment=part(20, caption=caption))
    restarted = SupportAlbums(Database(support.database.path))
    await restarted.append(OWNER, source(30), part(30))
    await restarted.append(OWNER, source(10), part(10, caption=caption))
    history = await support.history(ADMIN, receipt.ticket_id)
    assert len(history) == 1
    assert history[0].content_revision == 3
    expected = [part(10, caption=caption), part(20, caption=caption), part(30)]
    assert stored_media("album", history[0].body, history[0].file_id) == expected
    assert history[0].body.text == "🌐 Link\n🌐 Link\nCaption 30"
    assert [entity.offset for entity in history[0].body.entities] == [3, 11]
    assert len(await rows(support, "support_inputs")) == 3
    assert len(await rows(support, "support_delivery_intents")) == 1
    assert await rows(support, "support_history_refreshes") == [
        {"message_id": receipt.message_id, "content_revision": 3}
    ]


async def test_concurrent_parts_are_serialized_into_one_message_and_one_notification(store):
    support, albums = store
    receipt = await begin(albums)
    results = await asyncio.gather(
        *(albums.append(OWNER, source(number), part(number)) for number in range(11, 20))
    )
    assert {item.message_id for item in results} == {receipt.message_id}
    history = await support.history(ADMIN, receipt.ticket_id)
    assert history[0].content_revision == 10
    assert [
        item.file_id for item in stored_media("album", history[0].body, history[0].file_id)
    ] == [f"synthetic-file-{number}" for number in range(10, 20)]
    assert len(await rows(support, "support_delivery_intents")) == 1
    assert len(await rows(support, "support_messages")) == 1
    oversized_source, oversized_part = source(20), part(20)
    with pytest.raises(ValueError):
        await albums.append(OWNER, oversized_source, oversized_part)
    assert len(await rows(support, "support_media_parts")) == 10


async def test_duplicate_start_and_later_part_replay_without_changes_even_after_close(store):
    support, albums = store
    initial = await asyncio.gather(*(begin(albums) for _ in range(5)))
    receipt = initial[0]
    assert sum(not item.replayed for item in initial) == 1
    later = await asyncio.gather(*(albums.append(OWNER, source(11), part(11)) for _ in range(5)))
    assert sum(not item.replayed for item in later) == 1
    current = await support.get(OWNER, receipt.ticket_id)
    await support.close(OWNER, current.id, expected_revision=current.revision, now=NOW)
    before = await support.get(OWNER, current.id)
    assert (await begin(albums)).replayed
    assert (await albums.append(OWNER, source(11), part(11))).replayed
    assert await support.get(OWNER, current.id) == before
    assert len(await rows(support, "support_media_parts")) == 2


async def test_changed_duplicate_payload_or_destination_is_rejected_without_overwrite(store):
    support, albums = store
    receipt = await begin(albums)
    await albums.append(OWNER, source(11), part(11))
    changed_source, changed_part = source(11), part(99)
    with pytest.raises(TicketConflict):
        await albums.append(OWNER, changed_source, changed_part)
    replacement = NewTicket("Different subject")
    with pytest.raises(TicketConflict):
        await begin(albums, target=replacement)
    with pytest.raises(TicketConflict):
        await begin(albums, identifier=11)
    assert (await support.history(OWNER, receipt.ticket_id))[0].content_revision == 2


async def test_same_telegram_source_cannot_be_used_in_a_different_group_or_plain_reply(store):
    support, albums = store
    receipt = await begin(albums)
    await albums.begin(
        OWNER, source(20, group="group-two"), part(20), ExistingTicket(receipt.ticket_id), now=NOW
    )
    duplicate_source, duplicate_part = source(10, group="group-two"), part(10)
    with pytest.raises(TicketConflict):
        await albums.append(OWNER, duplicate_source, duplicate_part)
    await support.reply(OWNER, receipt.ticket_id, TEXT, source_key=source(30).key, now=NOW)
    reused_source, reused_part, initial_key = source(30), part(30), source(10).key
    with pytest.raises(TicketConflict):
        await albums.append(OWNER, reused_source, reused_part)
    with pytest.raises(TicketConflict):
        await support.reply(OWNER, receipt.ticket_id, TEXT, source_key=initial_key, now=NOW)
    assert len(await rows(support, "support_media_parts")) == 2


async def test_late_part_never_reopens_a_ticket_or_creates_an_extra_lifecycle_event(store):
    support, albums = store
    receipt = await begin(albums)
    await support.close(OWNER, receipt.ticket_id, expected_revision=1, now=NOW)
    before = await support.get(OWNER, receipt.ticket_id)
    events = await rows(support, "support_events")
    await albums.append(OWNER, source(11), part(11))
    after = await support.get(OWNER, receipt.ticket_id)
    assert after.status == "closed"
    assert after.closed_at == before.closed_at
    assert after.updated_at == before.updated_at
    assert after.revision == before.revision + 1
    assert await rows(support, "support_events") == events
    assert len(await rows(support, "support_delivery_intents")) == 1


async def test_admin_album_extension_does_not_replace_a_newer_public_reply_or_deadline(store):
    support, albums = store
    initial = await support.create(OWNER, "Help", TEXT, source_key="first", now=NOW)
    receipt = await begin(albums, actor=ADMIN, target=ExistingTicket(initial.ticket_id))
    answer = await support.get(OWNER, receipt.ticket_id)
    assert answer.last_admin_reply_at == NOW
    await support.reply(
        OWNER, initial.ticket_id, TEXT, source_key="newer", now=NOW + timedelta(hours=1)
    )
    before = await support.get(OWNER, receipt.ticket_id)
    await albums.append(ADMIN, source(11, actor=ADMIN), part(11))
    after = await support.get(OWNER, receipt.ticket_id)
    assert after.status == "open"
    assert after.waiting_for == "admin"
    assert after.updated_at == before.updated_at
    assert after.last_admin_reply_at is None
    assert len(await rows(support, "support_delivery_intents")) == 3


async def test_late_admin_part_does_not_extend_the_48_hour_auto_close_clock(store):
    support, albums = store
    initial = await support.create(OWNER, "Help", TEXT, source_key="first", now=NOW)
    await begin(albums, actor=ADMIN, target=ExistingTicket(initial.ticket_id))
    await albums.append(ADMIN, source(11, actor=ADMIN), part(11))
    assert await support.auto_close(now=NOW + timedelta(hours=48)) == (initial.ticket_id,)


async def test_role_revocation_and_foreign_private_chat_fail_closed(store):
    support, albums = store
    initial = await begin(albums)
    await begin(albums, actor=ADMIN, target=ExistingTicket(initial.ticket_id))
    revoked = Actor(ADMIN.user_id)
    admin_source, incoming = source(11, actor=ADMIN), part(11)
    with pytest.raises(TicketUnavailable):
        await albums.append(revoked, admin_source, incoming)
    target = ExistingTicket(initial.ticket_id)
    with pytest.raises(TicketUnavailable):
        await begin(albums, actor=revoked, target=target)
    foreign_chat = source(11)
    with pytest.raises(ValueError):
        await albums.append(OTHER, foreign_chat, incoming)
    displayed = Displayed(initial.message_id, 1)
    with pytest.raises(TicketUnavailable):
        await albums.source_ids(OTHER, initial.ticket_id, displayed)
    assert len(await rows(support, "support_media_parts")) == 2


async def test_unknown_group_is_not_captured_and_groups_are_isolated_between_actors(store):
    support, albums = store
    receipt = await begin(albums)
    assert await albums.append(OTHER, source(actor=OTHER), part()) is None
    other = await begin(albums, actor=OTHER)
    assert other.ticket_id != receipt.ticket_id
    assert (
        await albums.append(OTHER, source(11, actor=OTHER), part(11))
    ).ticket_id == other.ticket_id
    assert (await support.history(OWNER, receipt.ticket_id))[0].content_revision == 1


@pytest.mark.parametrize("first_kind,next_kind", [("photo", "document"), ("audio", "video")])
async def test_mixed_document_audio_groups_reject_the_new_part_without_losing_the_first(
    store, first_kind, next_kind
):
    support, albums = store
    receipt = await begin(albums, attachment=part(kind=first_kind))
    incoming, next_source = part(11, kind=next_kind), source(11)
    with pytest.raises(ValueError):
        await albums.append(OWNER, next_source, incoming)
    assert (await support.history(OWNER, receipt.ticket_id))[0].content_revision == 1
    assert len(await rows(support, "support_media_parts")) == 1


async def test_voice_is_not_accepted_as_an_album_and_first_part_failure_rolls_back_everything(
    store,
):
    support, albums = store
    voice = part(kind="voice")
    with pytest.raises(ValueError):
        await begin(albums, attachment=voice)
    async with support.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_part BEFORE INSERT ON support_media_parts "
            "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await begin(albums)
    for table in (
        "support_tickets",
        "support_messages",
        "support_inputs",
        "support_delivery_intents",
    ):
        assert await rows(support, table) == []


async def test_late_album_part_does_not_consume_a_new_faq_input(store):
    support, albums = store
    await begin(albums)
    inputs = InputCoordinator(support.database)
    inputs.register(FEATURE, cancel_context)
    await FaqInputs(inputs).begin(
        OWNER.user_id,
        EditKind.ROOT,
        entry_id=0,
        selected=EditField.BODY,
        after_message_id=50,
        origin_token="synthetic-origin",
        expected_revision=1,
        update_id=100,
        now=NOW,
    )
    before = await inputs.current(OWNER.user_id, now=NOW)
    await albums.append(OWNER, source(11), part(11))
    assert await inputs.current(OWNER.user_id, now=NOW) == before


async def test_display_receipt_for_old_snapshot_does_not_clear_newly_appended_file(store):
    support, albums = store
    receipt = await begin(albums)
    original = (await support.history(ADMIN, receipt.ticket_id))[0]
    await albums.append(OWNER, source(11), part(11))
    await support.record_displayed(
        ADMIN, receipt.ticket_id, (Displayed(original.id, original.content_revision),), now=NOW
    )
    assert await support.unseen(ADMIN, receipt.ticket_id) == 1
    assert (await support.directory(ADMIN)).tickets[0].unseen_messages == 1
    await support.record_displayed(ADMIN, receipt.ticket_id, (Displayed(original.id, 2),), now=NOW)
    assert await support.unseen(ADMIN, receipt.ticket_id) == 0
    await support.record_displayed(
        ADMIN, receipt.ticket_id, (Displayed(original.id, 1),), now=NOW + timedelta(hours=1)
    )
    assert (await rows(support, "support_message_views"))[0]["displayed_revision"] == 2
    assert await support.unseen(ADMIN, receipt.ticket_id) == 0


async def test_future_display_revision_is_rejected_atomically(store):
    support, albums = store
    receipt = await begin(albums)
    await albums.append(OWNER, source(11), part(11))
    another = await support.reply(OWNER, receipt.ticket_id, TEXT, source_key="another", now=NOW)
    displays = (Displayed(another.message_id, 1), Displayed(receipt.message_id, 3))
    with pytest.raises(TicketUnavailable):
        await support.record_displayed(ADMIN, receipt.ticket_id, displays, now=NOW)
    assert await rows(support, "support_message_views") == []


async def test_source_cleanup_candidates_include_only_own_files_in_rendered_revision(store):
    support, albums = store
    receipt = await begin(albums, identifier=20)
    await albums.append(OWNER, source(10), part(10))
    assert await albums.source_ids(OWNER, receipt.ticket_id, Displayed(receipt.message_id, 1)) == (
        20,
    )
    assert await albums.source_ids(OWNER, receipt.ticket_id, Displayed(receipt.message_id, 2)) == (
        10,
        20,
    )
    future = Displayed(receipt.message_id, 3)
    current = Displayed(receipt.message_id, 2)
    with pytest.raises(TicketUnavailable):
        await albums.source_ids(OWNER, receipt.ticket_id, future)
    with pytest.raises(TicketUnavailable):
        await albums.source_ids(ADMIN, receipt.ticket_id, current)


async def test_existing_creation_and_closed_reply_rules_still_apply_to_first_album_part(store):
    support, albums = store
    receipt = await begin(albums)
    other_source, incoming = source(20, group="other"), part(20)
    with pytest.raises(TicketRule, match="Support lifecycle"):
        await albums.begin(OWNER, other_source, incoming, TARGET, now=NOW)
    await support.close(OWNER, receipt.ticket_id, expected_revision=1, now=NOW)
    target = ExistingTicket(receipt.ticket_id)
    with pytest.raises(TicketRule):
        await albums.begin(OWNER, other_source, incoming, target, now=NOW)


@pytest.mark.parametrize("identifier,revision", [(True, 1), (1, True), (0, 1), (1, 0)])
def test_display_identity_requires_positive_real_integers(identifier, revision):
    with pytest.raises(ValueError):
        Displayed(identifier, revision)


@pytest.mark.parametrize("group", ["", "x" * 257, "line\nbreak", "delete\x7f"])
def test_group_reference_rejects_empty_oversized_and_control_characters(group):
    with pytest.raises(ValueError):
        AlbumSource(100, group, 1)


async def test_schema8_upgrade_keeps_old_display_receipts_and_history(tmp_path):
    database = Database(tmp_path / "schema8.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:8]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    support = SupportRepository(database)
    receipt = await support.create(OWNER, "Retained", TEXT, source_key="legacy", now=NOW)
    async with database.transaction() as connection:
        await connection.execute(
            "INSERT INTO support_message_views VALUES(?,?,?,?)",
            (ADMIN.user_id, receipt.ticket_id, receipt.message_id, to_timestamp(NOW)),
        )
    await migrate(database)
    await migrate(database)
    assert await support.unseen(ADMIN, receipt.ticket_id) == 0
    assert (await support.history(OWNER, receipt.ticket_id))[0].body == TEXT.body
    assert (await support.history(OWNER, receipt.ticket_id))[0].content_revision == 1
    assert await rows(support, "support_media_groups") == []
