"""One-shot support prompts share input ownership and atomic posting receipts."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.interaction import (
    FEATURE as FAQ_FEATURE,
)
from sui_bot.faq.editing.interaction import (
    FaqInputs,
)
from sui_bot.faq.editing.interaction import (
    cancel_context as cancel_faq,
)
from sui_bot.faq.editing.models import EditField, EditKind, EditPhase
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.support import posting
from sui_bot.support.album_models import AlbumSource
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.forms.interaction import SupportInputs
from sui_bot.support.forms.models import FormKind, FormPhase, FormUnavailable
from sui_bot.support.forms.store import FEATURE, cancel_context
from sui_bot.support.models import Actor, Payload, TicketRule
from sui_bot.support.repository import SupportRepository

NOW = datetime(2026, 12, 12, tzinfo=UTC)
OWNER, OTHER, ADMIN = Actor(100), Actor(200), Actor(900, True)
TOPIC = Payload(RichText(" Connection problem "))
BODY = Payload(RichText("🌐 Help", (Entity("bold", 3, 4),)))
PHOTO = Payload(RichText("Caption"), "photo", "synthetic-photo", "fixture.png", "image/png")


def read_body():
    return BODY


def configured(database):
    coordinator = InputCoordinator(database)
    coordinator.register(FEATURE, cancel_context)
    coordinator.register(FAQ_FEATURE, cancel_faq)
    return SupportInputs(coordinator)


@pytest.fixture
async def store(tmp_path):
    database = Database(tmp_path / "forms.sqlite")
    await migrate(database)
    return SupportRepository(database), configured(database)


async def prompt(inputs, *, actor=OWNER, kind=FormKind.CREATE, ticket=None, update=100, **kwargs):
    # Recreate an outstanding two-step form from v63. The dispatcher now opens
    # directly in message phase. Legacy forms still need all receipt checks.
    created = await inputs.begin(
        actor,
        kind,
        ticket_id=ticket,
        username="Example",
        origin_token="synthetic-origin",
        after_message_id=1,
        update_id=update,
        now=NOW,
        **kwargs,
    )

    if kind == FormKind.CREATE:
        async with inputs.coordinator.database.transaction() as conn:
            await conn.execute("UPDATE support_forms SET phase='topic' WHERE id=?", (created.id,))
        return await inputs.get(created.id, actor, now=NOW)
    return created


async def send(inputs, payload=TOPIC, *, actor=OWNER, update=101, message=2, **kwargs):
    context = await inputs.coordinator.current(actor.user_id, now=NOW)
    assert context is not None
    return await inputs.capture(context, actor, update, message, lambda: payload, now=NOW, **kwargs)


async def ready(inputs):
    form = await prompt(inputs)
    await send(inputs)
    return form


async def count(database, table):
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_topic_prompt_creates_no_empty_ticket_and_first_message_finishes_input(store):
    support, inputs = store
    form = await prompt(inputs)
    assert form.phase == FormPhase.TOPIC
    assert form.ticket_id is None
    assert await count(support.database, "support_tickets") == 0
    topic = await send(inputs)
    assert topic.form.phase == FormPhase.MESSAGE
    assert topic.form.subject == TOPIC.body.text
    assert await count(support.database, "support_messages") == 0
    result = await send(inputs, BODY, update=102, message=3)
    assert result.form.phase == FormPhase.SAVED
    assert result.form.submitted_message_id == 3
    assert result.form.result_message_id == result.receipt.message_id
    assert result.form.origin_token == form.origin_token
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) is None
    history = await support.history(OWNER, result.receipt.ticket_id)
    assert history[0].body == BODY.body
    assert (await support.get(OWNER, result.receipt.ticket_id)).subject == TOPIC.body.text
    assert await count(support.database, "support_delivery_intents") == 1
    assert await count(support.database, "support_presentation_intents") == 1


async def test_pending_form_survives_restart_and_saved_form_is_not_a_new_input_prompt(store):
    support, inputs = store
    form = await ready(inputs)
    restarted = configured(Database(support.database.path))
    assert (await restarted.get(form.id, OWNER, now=NOW)).phase == FormPhase.MESSAGE
    context = await restarted.coordinator.current(OWNER.user_id, now=NOW)
    result = await send(restarted, BODY, update=102, message=3)
    with pytest.raises(InputUnavailable):
        await restarted.capture(context, OWNER, 103, 4, lambda: BODY, now=NOW)
    assert await count(support.database, "support_messages") == 1
    assert (await restarted.get(form.id, OWNER, now=NOW + timedelta(days=2))) == result.form


async def test_reply_is_explicit_and_does_not_change_the_customer_ticket_on_prompt_or_cancel(store):
    support, inputs = store
    first = await support.create(OWNER, "Help", BODY, source_key="first", now=NOW)
    before = await support.get(OWNER, first.ticket_id)
    form = await prompt(inputs, kind=FormKind.REPLY, ticket=first.ticket_id)
    assert form.phase == FormPhase.MESSAGE
    assert await support.get(OWNER, first.ticket_id) == before
    await inputs.cancel(form.id, OWNER, 101, now=NOW)
    assert await support.get(OWNER, first.ticket_id) == before
    assert (await inputs.get(form.id, OWNER, now=NOW)).phase == FormPhase.CANCELLED
    await prompt(inputs, kind=FormKind.REPLY, ticket=first.ticket_id, update=102)
    posted = await send(inputs, PHOTO, update=103)
    assert posted.receipt.ticket_id == first.ticket_id
    assert len(await support.history(OWNER, first.ticket_id)) == 2
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) is None


async def test_administrator_reply_and_private_note_reuse_the_existing_posting_rules(store):
    support, inputs = store
    first = await support.create(OWNER, "Help", BODY, source_key="first", now=NOW)
    await prompt(inputs, actor=ADMIN, kind=FormKind.REPLY, ticket=first.ticket_id)
    answer = await send(inputs, BODY, actor=ADMIN)
    assert (await support.get(OWNER, first.ticket_id)).waiting_for == "user"
    assert answer.form.requires_admin
    await prompt(inputs, actor=ADMIN, kind=FormKind.NOTE, ticket=first.ticket_id, update=102)
    invalid = await send(inputs, PHOTO, actor=ADMIN, update=103, message=3)
    assert invalid.invalid
    posted = await send(inputs, BODY, actor=ADMIN, update=104, message=4)
    assert posted.receipt is not None
    assert len(await support.history(OWNER, first.ticket_id)) == 2
    assert len(await support.history(ADMIN, first.ticket_id)) == 3
    assert await count(support.database, "support_delivery_intents") == 2


async def test_admin_role_is_rechecked_before_form_access_capture_and_cancel(store):
    support, inputs = store
    first = await support.create(OWNER, "Help", BODY, source_key="first", now=NOW)
    form = await prompt(inputs, actor=ADMIN, kind=FormKind.REPLY, ticket=first.ticket_id)
    context = await inputs.coordinator.current(ADMIN.user_id, now=NOW)
    revoked = Actor(ADMIN.user_id)
    with pytest.raises(FormUnavailable):
        await inputs.get(form.id, revoked, now=NOW)
    with pytest.raises(FormUnavailable):
        await inputs.capture(context, revoked, 101, 2, lambda: BODY, now=NOW)
    with pytest.raises(FormUnavailable):
        await inputs.cancel(form.id, revoked, 101, now=NOW)
    assert await count(support.database, "support_messages") == 1
    assert (await inputs.get(form.id, ADMIN, now=NOW)).phase == FormPhase.MESSAGE


async def test_foreign_actor_cannot_read_or_submit_another_actors_form(store):
    _, inputs = store
    form = await prompt(inputs)
    context = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    with pytest.raises(FormUnavailable):
        await inputs.get(form.id, OTHER, now=NOW)
    with pytest.raises(InputUnavailable):
        await inputs.capture(context, OTHER, 101, 2, lambda: BODY, now=NOW)


async def test_closed_reply_and_customer_note_are_rejected_before_start(store):
    support, inputs = store
    first = await support.create(OWNER, "Help", BODY, source_key="first", now=NOW)
    with pytest.raises(TicketRule):
        await prompt(inputs, kind=FormKind.NOTE, ticket=first.ticket_id)
    await support.close(OWNER, first.ticket_id, expected_revision=1, now=NOW)
    with pytest.raises(TicketRule):
        await prompt(inputs, kind=FormKind.REPLY, ticket=first.ticket_id)
    form = await prompt(inputs, actor=ADMIN, kind=FormKind.NOTE, ticket=first.ticket_id)
    assert form.phase == FormPhase.MESSAGE


async def test_ticket_closed_after_prompt_cancels_input_without_saving_a_late_public_reply(store):
    support, inputs = store
    first = await support.create(OWNER, "Help", BODY, source_key="first", now=NOW)
    form = await prompt(inputs, kind=FormKind.REPLY, ticket=first.ticket_id)
    await support.close(OWNER, first.ticket_id, expected_revision=1, now=NOW)
    result = await send(inputs, BODY)
    assert result.rejection == "ticket_closed"
    assert result.form.phase == FormPhase.CANCELLED
    assert result.form.id == form.id
    assert await count(support.database, "support_messages") == 1
    assert await count(support.database, "support_presentation_intents") == 0
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) is None


async def test_atomic_create_gate_is_rechecked_after_topic_when_another_operation_creates_ticket(
    store,
):
    support, inputs = store
    await ready(inputs)
    first = await support.create(OWNER, "Other entry", BODY, source_key="other", now=NOW)
    result = await send(inputs, BODY, update=102, message=3)
    assert result.rejection == "active_ticket"
    assert result.form.phase == FormPhase.CANCELLED
    assert (await support.get(OWNER, first.ticket_id)).subject == "Other entry"
    assert await count(support.database, "support_messages") == 1
    assert await count(support.database, "support_inputs") == 1


async def test_media_or_album_cannot_be_mistaken_for_a_topic(store):
    support, inputs = store
    form = await prompt(inputs)
    invalid = await send(inputs, PHOTO, group_id="synthetic-group")
    assert invalid.invalid
    assert invalid.form.phase == FormPhase.TOPIC
    assert await count(support.database, "support_tickets") == 0
    assert (await inputs.get(form.id, OWNER, now=NOW)).subject is None
    context = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    assert context.after_update_id == 101
    assert (await send(inputs, update=102, message=3)).form.phase == FormPhase.MESSAGE


async def test_final_creation_rejection_preserves_the_actual_cooldown_time(store):
    support, inputs = store
    await ready(inputs)
    first = await support.create(OWNER, "Other entry", BODY, source_key="other", now=NOW)
    await support.close(OWNER, first.ticket_id, expected_revision=1, now=NOW)
    result = await send(inputs, BODY, update=102, message=3)
    assert result.rejection == "creation_cooldown"
    assert result.retry_at == NOW + timedelta(hours=1)
    assert result.form.phase == FormPhase.CANCELLED
    assert await count(support.database, "support_messages") == 1


async def test_invalid_native_input_preserves_form_but_advances_source_ordering(store):
    _, inputs = store
    form = await ready(inputs)
    context = await inputs.coordinator.current(OWNER.user_id, now=NOW)

    def unsupported():
        raise ValueError("Synthetic unsupported message")

    invalid = await inputs.capture(context, OWNER, 102, 3, unsupported, now=NOW)
    assert invalid.invalid
    assert invalid.form.id == form.id
    with pytest.raises(InputUnavailable):
        await inputs.capture(context, OWNER, 102, 3, read_body, now=NOW)
    assert (await send(inputs, BODY, update=103, message=4)).receipt is not None


async def test_old_telegram_message_or_expired_form_cannot_be_used_as_current_answer(store):
    support, inputs = store
    form = await prompt(inputs)
    context = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    with pytest.raises(FormUnavailable):
        await inputs.capture(context, OWNER, 101, 1, read_body, now=NOW)
    expired = NOW + timedelta(hours=1)
    with pytest.raises(FormUnavailable):
        await inputs.get(form.id, OWNER, now=expired)
    with pytest.raises(InputUnavailable):
        await inputs.capture(context, OWNER, 101, 2, read_body, now=expired)
    assert await count(support.database, "support_tickets") == 0


async def test_replacing_form_and_closing_an_old_prompt_do_not_cancel_the_new_one(store):
    _, inputs = store
    first = await prompt(inputs)
    second = await prompt(inputs, update=101)
    assert first.id != second.id
    assert (await inputs.get(first.id, OWNER, now=NOW)).phase == FormPhase.CANCELLED
    with pytest.raises(FormUnavailable):
        await inputs.cancel(first.id, OWNER, 102, now=NOW)
    assert (await inputs.get(second.id, OWNER, now=NOW)).phase == FormPhase.TOPIC
    assert (await send(inputs, update=102)).form.id == second.id


async def test_switching_between_faq_and_support_cancels_only_the_old_feature_atomically(store):
    support, inputs = store
    faq = FaqInputs(inputs.coordinator)
    draft = await faq.begin(
        OWNER.user_id,
        EditKind.ROOT,
        entry_id=0,
        selected=EditField.BODY,
        after_message_id=1,
        origin_token="synthetic-faq-origin",
        expected_revision=1,
        update_id=99,
        now=NOW,
    )
    form = await prompt(inputs)
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT phase FROM faq_edit_drafts WHERE id=?", (draft.id,)) as cursor,
    ):
        assert (await cursor.fetchone())[0] == EditPhase.CANCELLED
    await inputs.coordinator.cancel(OWNER.user_id, 101, now=NOW)
    assert (await inputs.get(form.id, OWNER, now=NOW)).phase == FormPhase.CANCELLED
    assert await count(support.database, "support_tickets") == 0


async def test_failed_begin_rolls_back_cancellation_of_an_existing_input(store):
    support, inputs = store
    form = await prompt(inputs)
    await support.create(OWNER, "Concurrent", BODY, source_key="other", now=NOW)
    before = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    with pytest.raises(TicketRule):
        await prompt(inputs, update=101)
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) == before
    assert (await inputs.get(form.id, OWNER, now=NOW)).phase == FormPhase.TOPIC


async def test_duplicate_concurrent_submissions_commit_only_one_reply(store):
    support, inputs = store
    await ready(inputs)
    context = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    results = await asyncio.gather(
        *(inputs.capture(context, OWNER, 102, 3, lambda: BODY, now=NOW) for _ in range(6)),
        return_exceptions=True,
    )
    assert sum(isinstance(item, InputUnavailable) for item in results) == 5
    assert await count(support.database, "support_tickets") == 1
    assert await count(support.database, "support_messages") == 1
    assert await count(support.database, "support_presentation_intents") == 1


async def test_album_first_part_and_form_finish_share_one_commit_and_later_files_do_not_need_prompt(
    store,
):
    support, inputs = store
    await ready(inputs)
    result = await send(inputs, PHOTO, update=102, message=3, group_id="synthetic-group")
    assert result.form.phase == FormPhase.SAVED
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) is None
    await SupportAlbums(support.database).append(
        OWNER,
        AlbumSource(OWNER.user_id, "synthetic-group", 4),
        # A second native element arrives independently of the already-finished form.
        Attachment("photo", "synthetic-second-photo", RichText("Second caption")),
    )
    history = await support.history(OWNER, result.receipt.ticket_id)
    assert len(history) == 1
    assert history[0].content_revision == 2
    assert await count(support.database, "support_delivery_intents") == 1


async def test_voice_is_a_supported_single_reply_but_not_an_album_element(store):
    support, inputs = store
    await ready(inputs)
    voice = Payload(RichText("Voice caption"), "voice", "synthetic-voice", mime_type="audio/ogg")
    invalid = await send(inputs, voice, update=102, message=3, group_id="synthetic-group")
    assert invalid.invalid
    assert await count(support.database, "support_tickets") == 0
    saved = await send(inputs, voice, update=103, message=4)
    history = await support.history(OWNER, saved.receipt.ticket_id)
    assert history[0].content_type == "voice"
    assert history[0].file_id == voice.file_id
    assert history[0].mime_type == voice.mime_type
    assert history[0].body == voice.body


async def test_partial_posting_value_error_rolls_back_domain_writes_but_keeps_retryable_input(
    store, monkeypatch
):
    support, inputs = store
    await ready(inputs)
    original = posting.create

    async def broken(*args, **kwargs):
        await original(*args, **kwargs)
        raise ValueError("Synthetic failure after posting")

    monkeypatch.setattr(posting, "create", broken)
    result = await send(inputs, BODY, update=102, message=3)
    assert result.invalid
    assert result.form.phase == FormPhase.MESSAGE
    for table in (
        "support_tickets",
        "support_messages",
        "support_inputs",
        "support_delivery_intents",
    ):
        assert await count(support.database, table) == 0
    monkeypatch.setattr(posting, "create", original)
    assert (await send(inputs, BODY, update=103, message=4)).receipt is not None


async def test_presentation_receipt_failure_rolls_back_posting_form_and_coordinator_cursor(store):
    support, inputs = store
    form = await ready(inputs)
    before = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    async with support.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_presentation BEFORE INSERT ON support_presentation_intents "
            "BEGIN SELECT RAISE(ABORT,'synthetic failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await send(inputs, BODY, update=102, message=3)
    assert await count(support.database, "support_tickets") == 0
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) == before
    assert (await inputs.get(form.id, OWNER, now=NOW)).phase == FormPhase.MESSAGE
    async with support.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_presentation")
    assert (await send(inputs, BODY, update=102, message=3)).receipt is not None


@pytest.mark.parametrize(
    "kind,ticket", [("create", None), (FormKind.CREATE, 1), (FormKind.REPLY, None)]
)
async def test_invalid_form_destination_is_rejected(store, kind, ticket):
    _, inputs = store
    with pytest.raises(ValueError):
        await prompt(inputs, kind=kind, ticket=ticket)


async def test_schema9_upgrade_preserves_current_faq_input_and_adds_empty_support_forms(tmp_path):
    database = Database(tmp_path / "schema9.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:9]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    inputs = configured(database)
    draft = await FaqInputs(inputs.coordinator).begin(
        OWNER.user_id,
        EditKind.ROOT,
        entry_id=0,
        selected=EditField.BODY,
        after_message_id=1,
        origin_token="synthetic-origin",
        expected_revision=1,
        update_id=100,
        now=NOW,
    )
    before = await inputs.coordinator.current(OWNER.user_id, now=NOW)
    await migrate(database)
    assert await inputs.coordinator.current(OWNER.user_id, now=NOW) == before
    assert before.reference == draft.id
    assert await count(database, "support_forms") == 0
