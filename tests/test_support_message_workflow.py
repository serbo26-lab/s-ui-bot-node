"""Complete support submissions use the actual dispatcher, SQL and local Telegram transport."""

import pytest
from aiogram.types import Chat, Message, PhotoSize

from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.support.forms.store import FEATURE, cancel_context
from sui_bot.support.media import decode_album
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.faq.views import FAQ_VIEW
from tests.support.telegram_app import NOW, OWNER, Harness, create_harness, next_message_date


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def current(app):
    coordinator = InputCoordinator(app.database)
    coordinator.register(FEATURE, cancel_context)
    return await coordinator.current(1, now=NOW)


async def count(app, table):
    assert table in {"support_tickets", "support_messages", "support_delivery_intents"}
    async with (
        app.database.connect() as connection,
        connection.execute(f"SELECT COUNT(*) FROM {table}") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def begin(app):
    await app.text("/support")
    await app.click("create")


async def ticket(app):
    await begin(app)
    await app.text("First public question")
    return (await SupportRepository(app.database).directory(Actor(1))).tickets[0].ticket


async def test_first_message_and_formatted_body_create_one_ticket_only_after_submission(app):
    await begin(app)
    assert await count(app, "support_tickets") == 0
    prompt = app.session.card_id
    assert "Опишите проблему" in app.card_text()
    await app.text("Formatted question", entities=[{"type": "bold", "offset": 0, "length": 9}])
    assert await count(app, "support_tickets") == 1
    assert await count(app, "support_messages") == 1
    assert await current(app) is None
    history = await SupportRepository(app.database).history(Actor(1), 1)
    assert history[0].body.entities == (Entity("bold", 0, 9),)
    assert any(
        call.message_id == prompt
        for call in app.session.calls
        if call.__api_method__ == "deleteMessage"
    )


async def test_reply_is_one_shot_and_does_not_create_another_ticket(app):
    saved = await ticket(app)
    await app.text("/support")
    await app.click("ticket_0")
    await app.click("reply")
    await app.text("One reply")
    history = await SupportRepository(app.database).history(Actor(1), saved.id)
    assert [item.body.text for item in history] == ["First public question", "One reply"]
    assert await current(app) is None
    assert await count(app, "support_tickets") == 1


async def test_cancel_keeps_existing_ticket_and_does_not_create_an_empty_one(app):
    await begin(app)
    await app.click("close")
    assert await current(app) is None
    assert await count(app, "support_tickets") == 0


async def test_an_old_prompt_cannot_cancel_its_replacement(app):
    await begin(app)
    old = app.button_data("close")
    old_id = app.session.card_id
    await app.text("/support")
    await app.click("create")
    selected = await current(app)
    await app.click("close", data=old, message_id=old_id)
    assert (await current(app)).id == selected.id
    await app.text("New body")
    assert await count(app, "support_tickets") == 1


async def test_pending_first_message_survives_dispatcher_reconstruction(app):
    await begin(app)
    restart = Harness(app.bot, app.database, app.settings, app.session)
    restart.updates = app.updates
    await restart.text("Restart body")
    result = (await SupportRepository(app.database).directory(Actor(1))).tickets[0].ticket
    assert result.subject == "Restart body"
    assert await current(app) is None


async def test_active_ticket_gate_returns_sql_guidance_without_starting_input(app):
    await ticket(app)
    await app.text("/support")
    assert "Ожидает ответа поддержки" in app.card_text()
    assert app.button_data("ticket_0")
    assert app.button_data("filter_all")
    assert not any(
        b.callback_data.endswith(":create")
        for row in app.session.markup.inline_keyboard
        for b in row
    )
    assert await current(app) is None
    assert await count(app, "support_tickets") == 1


async def test_administrator_note_is_private_and_does_not_notify_or_move_the_deadline(app):
    support = SupportRepository(app.database)
    receipt = await support.create(
        Actor(100), "Foreign question", Payload(RichText("Public")), source_key="foreign", now=NOW
    )
    await app.text("/admin")
    await app.click("support")
    await app.click("ticket_0")
    await app.click("note")
    await app.text("Private administrative note")
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert history[-1].is_note
    assert history[-1].sender_role == "note"
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 1
    assert await count(app, "support_delivery_intents") == 1
    assert (await support.get(Actor(1, True), receipt.ticket_id)).last_admin_reply_at is None


async def photo(app, group, number, *, captioned=True):
    app.session.counter += 1
    await app.feed(
        message=Message(
            message_id=app.session.counter,
            date=next_message_date(),
            chat=Chat(id=1, type="private"),
            from_user=OWNER,
            photo=[
                PhotoSize(
                    file_id=f"synthetic-photo-{number}",
                    file_unique_id=f"unique-{number}",
                    width=100,
                    height=100,
                )
            ],
            caption=f"Photo {number}" if captioned else None,
            media_group_id=group,
        )
    )


async def test_album_parts_append_to_one_message_after_form_input_has_finished(app):
    await begin(app)
    await photo(app, "synthetic-group", 1)
    assert await current(app) is None
    await photo(app, "synthetic-group", 2)
    history = await SupportRepository(app.database).history(Actor(1), 1)
    assert len(history) == 1
    assert history[0].content_revision == 2
    assert history[0].content_type == "album"


async def test_photo_without_caption_creates_one_descriptive_ticket(app):
    await begin(app)
    await photo(app, None, 1, captioned=False)
    assert await current(app) is None
    assert (await SupportRepository(app.database).get(Actor(1), 1)).subject == "Фото"
    assert await count(app, "support_messages") == 1


async def test_invalid_empty_input_retains_the_prompt_and_original_input(app):
    await begin(app)
    await app.text("   ")
    assert await current(app) is not None
    assert await count(app, "support_tickets") == 0
    assert "не подходит" in app.card_text()
    assert all(call.__api_method__ != "deleteMessage" for call in app.session.calls)


async def test_navigation_to_faq_ends_support_input_without_saving_a_ticket(app):
    await begin(app)
    await app.text("/faq")
    assert await current(app) is None
    assert await count(app, "support_tickets") == 0


async def test_late_album_part_does_not_consume_a_newer_faq_input(app):
    await begin(app)
    await photo(app, "synthetic-late", 1)
    await app.manage()
    await app.click("body")
    # This current feature is intentionally different from support.input.
    coordinator = InputCoordinator(app.database)
    from sui_bot.faq.editing.interaction import FEATURE as FAQ_FEATURE
    from sui_bot.faq.editing.interaction import cancel_context as faq_cancel

    coordinator.register(FAQ_FEATURE, faq_cancel)
    before = await coordinator.current(1, now=NOW)
    assert before.feature == FAQ_FEATURE
    await photo(app, "synthetic-late", 2)
    assert (await coordinator.current(1, now=NOW)).id == before.id
    history = await SupportRepository(app.database).history(Actor(1), 1)
    assert history[0].content_revision == 2
    assert len(decode_album(history[0].file_id, history[0].body)) == 2
    await app.text("New FAQ body")
    assert await count(app, "support_messages") == 1


async def test_late_album_part_refreshes_only_the_same_active_history_page(app):
    await begin(app)
    await photo(app, "synthetic-refresh", 1)
    await photo(app, "synthetic-refresh", 2)
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    before = len(app.session.calls)
    await worker.cycle()
    calls = [
        call for call in app.session.calls[before:] if call.__api_method__ == "editMessageText"
    ]
    assert calls
    native = calls[-1].rich_message
    media = [block for block in native.blocks if str(block.type) == "photo"]
    assert len(media) == 2
    finished = len(app.session.calls)
    await worker.cycle()
    assert len(app.session.calls) == finished


async def test_late_album_does_not_replace_a_newer_faq_screen(app):
    await begin(app)
    await photo(app, "synthetic-newer", 1)
    await app.text("/faq")
    card = app.session.card_id
    data = app.button_data("close")
    await photo(app, "synthetic-newer", 2)
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    before = len(app.session.calls)
    await worker.cycle()
    # An independently open history may refresh; the newer FAQ card stays intact.
    assert all(
        call.message_id != card
        for call in app.session.calls[before:]
        if call.__api_method__.startswith("editMessage")
    )
    faq = await NavigationRepository(app.database).resolve(
        data, 1, 1, card, now=NOW, administrator=True
    )
    assert faq.view.state.route == FAQ_VIEW


async def test_closed_ticket_during_reply_input_preserves_original_and_creates_no_reply(app):
    saved = await ticket(app)
    await app.text("/support")
    await app.click("ticket_0")
    await app.click("reply")
    repository = SupportRepository(app.database)
    current_ticket = await repository.get(Actor(1), saved.id)
    await repository.close(Actor(1), saved.id, expected_revision=current_ticket.revision, now=NOW)
    await app.text("Must not be saved to a closed ticket")
    assert await count(app, "support_messages") == 1
    assert await current(app) is None
    assert "закрыто" in app.session.calls[-1].text


async def test_administrator_reply_sets_waiting_user_and_the_48_hour_deadline(app):
    repository = SupportRepository(app.database)
    receipt = await repository.create(
        Actor(100),
        "Foreign question",
        Payload(RichText("Public")),
        source_key="foreign-reply",
        now=NOW,
    )
    await app.text("/admin")
    await app.click("support")
    await app.click("ticket_0")
    await app.click("reply")
    await app.text("Public administrative answer")
    saved = await repository.get(Actor(1, True), receipt.ticket_id)
    assert saved.status == "answered"
    assert saved.waiting_for == "user"
    assert saved.last_admin_reply_at is not None
    assert await count(app, "support_delivery_intents") == 2


async def test_accepted_original_message_is_never_deleted_as_a_prompt(app):
    await begin(app)
    incoming = app.session.counter + 1
    await app.text("Keep original until its own verified cleanup")
    assert all(
        call.message_id != incoming
        for call in app.session.calls
        if call.__api_method__ == "deleteMessage"
    )
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    await worker.cycle()
    deleted = [
        call.message_id for call in app.session.calls if call.__api_method__ == "deleteMessage"
    ]
    assert incoming in deleted
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT p.phase FROM support_original_sources s JOIN support_input_cleanup c "
            "ON c.source_id=s.id JOIN support_presentations p ON p.view_token=c.proof_token "
            "WHERE s.actor_id=1 AND s.source_message_id=?",
            (incoming,),
        ) as cursor,
    ):
        assert (await cursor.fetchone())[0] == "complete"
        async with connection.execute(
            "SELECT 1 FROM support_ui_artifacts WHERE actor_id=1 AND message_id=?", (incoming,)
        ) as cursor:
            assert await cursor.fetchone() is None


async def test_display_failure_after_capture_does_not_roll_back_or_duplicate_the_saved_message(app):
    await begin(app)
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    sender = worker.before_tick.__self__
    original = sender._begin

    async def broken(intent):
        raise RuntimeError("Synthetic presentation interruption")

    sender._begin = broken
    with pytest.raises(RuntimeError):
        await app.text("Already saved; do not submit twice")
    assert await count(app, "support_messages") == 1
    assert await current(app) is None
    sender._begin = original
    await worker.cycle()
    assert await sender.intents.pending(now=NOW) == ()
    assert await count(app, "support_messages") == 1
    assert "Already saved; do not submit twice" in app.card_text()
