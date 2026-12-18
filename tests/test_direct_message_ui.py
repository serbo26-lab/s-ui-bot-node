"""Exercise the composed application, persistent forms and shared Telegram transport."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.types import Message, MessageEntity, PhotoSize, User

from sui_bot.direct_messages.delivery import DirectDeliveries
from sui_bot.direct_messages.forms import DirectMessages
from sui_bot.direct_messages.recipients import Recipients
from sui_bot.direct_messages.store import FEATURE, cancel_context
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.service import CustomerIntake
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.direct_messages.params import FORM
from sui_bot.telegram.direct_messages.worker import DirectMessageWorker
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import OWNER, Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path, test_users=(*range(10, 23), 42))


async def open_direct(app):
    await app.text("/admin")
    await app.click("direct_message")
    assert (await app.view()).state.route == FORM


async def preview(app, recipient="42", text="A synthetic direct message", entities=None):
    await open_direct(app)
    await app.text(recipient)
    await app.text(text, entities=entities)


async def form(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    service = DirectMessages(inputs, Recipients(CustomerRepository(app.database)), AsyncMock())
    params = (await app.view()).state.params
    return await service.get(params["form_id"], 1, now=datetime.now(UTC))


async def jobs(app):
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT id FROM telegram_delivery_jobs WHERE scope=?", (FEATURE,)
        ) as cursor,
    ):
        identifiers = [row[0] for row in await cursor.fetchall()]
    repository = DeliveryRepository(app.database)
    return [await repository.get(identifier) for identifier in identifiers]


def sent(app, recipient=42):
    return [
        call
        for call in app.session.calls
        if call.__api_method__ == "sendMessage" and call.chat_id == recipient
    ]


async def observe(app, identifier, username):
    await CustomerRepository(app.database).observe(
        TelegramIdentity(telegram_id=identifier, username=username, first_name="Example"),
        datetime.now(UTC),
    )


async def test_prototype_rejects_non_test_recipient_at_confirmation(app):
    await preview(app, recipient="44")
    await app.click("confirm")
    assert not await jobs(app)
    assert not sent(app, 44)
    assert (await form(app)).phase == "preview"


async def test_restored_unstarted_send_checks_current_recipient_policy(app):
    await preview(app)
    with patch("sui_bot.direct_messages.delivery.DirectDeliveries.advance", AsyncMock()):
        await app.click("confirm")
    assert (await jobs(app))[0].phase == "ready"
    restricted = app.settings.model_copy(update={"test_users": ()})
    for settings in (restricted, app.settings):
        delivery = DirectDeliveries(
            app.bot,
            app.database,
            settings.is_administrator,
            recipient_allowed=settings.allows_customer,
        )
        await delivery.tick()
        assert (await jobs(app))[0].phase == "failed"
        assert not sent(app)


async def test_public_intake_still_sends_to_valid_numeric_id_outside_registry(app):
    settings = CustomerIntake.model_validate(app.settings.model_dump() | {"test_users": ()})
    public = Harness(app.bot, app.database, settings, app.session)
    await preview(public, recipient="44")
    await public.click("confirm")
    assert (await jobs(public))[0].phase == "done"
    assert len(sent(public, 44)) == 1


async def test_numeric_unknown_preview_keeps_native_format_and_confirmation_sends_once(app):
    await preview(
        app, text="Example bold", entities=[MessageEntity(type="bold", offset=8, length=4)]
    )
    card = app.session.card_id
    assert "42" in app.card_text()
    assert "Предпросмотр" in app.card_text()
    assert (await form(app)).recipient.telegram_id == 42
    assert not sent(app)
    confirmation = app.button_data("confirm")
    await app.click("confirm")
    assert app.session.card_id == card
    assert (await jobs(app))[0].phase == "done"
    assert "Telegram подтвердил" in app.card_text()
    assert sent(app)[0].text == "Example bold"
    assert sent(app)[0].entities[0].type == "bold"
    assert sent(app)[0].parse_mode is None
    assert sent(app)[0].reply_markup is None
    await app.click("confirm", data=confirmation)
    await app.click("refresh")
    assert len(sent(app)) == 1
    assert len(await jobs(app)) == 1
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_edited_preview_invalidates_old_confirmation_and_cancel_sends_nothing(app):
    await preview(app)
    old = app.button_data("confirm")
    await app.click("edit")
    await app.text("Replacement text")
    await app.click("confirm", data=old)
    assert not sent(app)
    assert not await jobs(app)
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
    assert not await jobs(app)


async def test_exact_username_matches_require_explicit_pinned_id_and_keyset_pages(app):
    for identifier in range(10, 23):
        await observe(app, identifier, "SharedName")
    await open_direct(app)
    await app.text("@sHaReDnAmE")
    view = await app.view()
    assert "13" in app.card_text()
    assert len([name for name in view.state.actions if name.startswith("choose_")]) == 10
    await app.click("matches_next")
    view = await app.view()
    assert len([name for name in view.state.actions if name.startswith("choose_")]) == 3
    await app.click("matches_first")
    identifier = (await app.view()).state.actions["choose_0"]["telegram_id"]
    await app.click("choose_0")
    await observe(app, identifier, None)
    await app.text("Pinned recipient")
    await app.click("confirm")
    assert (await jobs(app))[0].recipient_id == identifier
    assert len(sent(app, identifier)) == 1


async def test_single_exact_username_uses_existing_customer_and_no_subscription(app):
    await observe(app, 42, "ExactName")
    await open_direct(app)
    await app.text("exactname")
    assert (await form(app)).recipient.telegram_id == 42
    assert "@ExactName" in app.card_text()
    await app.text("No subscription is required")
    await app.click("confirm")
    assert len(sent(app)) == 1


async def test_changed_ambiguous_match_is_not_redirected_and_refresh_uses_current_names(app):
    await observe(app, 42, "ExampleName")
    await observe(app, 43, "ExampleName")
    await open_direct(app)
    await app.text("ExampleName")
    view = await app.view()
    target = view.state.actions["choose_0"]["telegram_id"]
    await observe(app, target, "ChangedName")
    await app.click("choose_0")
    assert "недоступен" in app.session.calls[-1].text
    await app.click("refresh")
    assert "Найдено совпадений: 1" in app.card_text()
    assert (await form(app)).phase == "choose"
    assert not await jobs(app)


@pytest.mark.parametrize("recipient", ["@missing", "0", "two words"])
async def test_bad_recipient_keeps_prompt_and_creates_no_job(app, recipient):
    await open_direct(app)
    await app.text(recipient)
    assert (await form(app)).phase == "recipient"
    assert not await jobs(app)


async def test_photo_is_not_accepted_as_text_and_preview_input_does_not_replace_body(app):
    await open_direct(app)
    await app.text("42")
    await app.feed(
        message=Message(
            message_id=900,
            date=datetime.now(UTC),
            chat={"id": 1, "type": "private"},
            from_user=OWNER,
            caption="An image caption is not a direct text",
            photo=[PhotoSize(file_id="local", file_unique_id="unique", width=1, height=1)],
        )
    )
    assert "только текст" in app.card_text()
    assert (await form(app)).phase == "body"
    await app.text("Chosen text")
    await app.text("Do not replace the preview")
    assert (await form(app)).body.text == "Chosen text"
    await app.click("confirm")
    assert sent(app)[0].text == "Chosen text"


async def test_long_formatted_preview_paginates_without_losing_the_delivered_text(app):
    text = "😀" * 2000
    await preview(app, text=text, entities=[MessageEntity(type="italic", offset=0, length=4000)])
    assert "1/2" in app.card_text()
    await app.click("text_next")
    assert "2/2" in app.card_text()
    await app.click("text_previous")
    await app.click("confirm")
    assert sent(app)[0].text == text
    assert sent(app)[0].entities[0].length == 4000


async def test_preview_survives_composition_restart_and_queued_work_is_not_duplicated(app):
    await preview(app)
    original = await form(app)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("refresh")
    assert (await form(restarted)).id == original.id
    # Leave a committed operation queued to model shutdown before worker intake.
    with patch("sui_bot.direct_messages.delivery.DirectDeliveries.advance", AsyncMock()):
        await restarted.click("confirm")
    assert (await jobs(app))[0].phase == "ready"
    delivery = DirectDeliveries(
        app.bot,
        app.database,
        app.settings.is_administrator,
        recipient_allowed=app.settings.allows_customer,
    )
    await delivery.tick()
    await delivery.tick()
    assert len(sent(app)) == 1
    await restarted.click("refresh")
    assert "Telegram подтвердил" in restarted.card_text()


@pytest.mark.parametrize("kind,phase", [("forbidden", "failed"), ("network", "ambiguous")])
async def test_delivery_outcomes_are_explicit_and_refresh_does_not_resend(app, kind, phase):
    await preview(app)
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage" and method.chat_id == 42:
            app.session.calls.append(method)
            error = TelegramForbiddenError if kind == "forbidden" else TelegramNetworkError
            raise error(method=method, message="Synthetic delivery outcome")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await app.click("confirm")
        await app.click("refresh")
    assert (await jobs(app))[0].phase == phase
    assert len(sent(app)) == 1
    assert ("неизвестен" if kind == "network" else "не отправлено") in app.card_text()


async def test_result_card_failure_keeps_success_and_old_confirmation_cannot_resend(app):
    await preview(app)
    normal = app.session.make_request
    confirmation = app.button_data("confirm")

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "editMessageText":
            raise TelegramNetworkError(method=method, message="Synthetic card failure")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await app.click("confirm")
    assert (await jobs(app))[0].phase == "done"
    assert "операция сохранена" in app.session.calls[-1].text
    await app.click("confirm", data=confirmation)
    assert len(sent(app)) == 1


async def test_nonadministrator_cannot_open_capture_confirm_or_take_another_actors_form(app):
    await preview(app)
    before = await form(app)
    foreign = User(id=2, first_name="Other", is_bot=False)
    await app.click("confirm", actor=foreign)
    await app.text("Foreign input", actor=foreign)
    assert not await jobs(app)
    assert (await form(app)) == before
    revoked = Harness(
        app.bot, app.database, app.settings.model_copy(update={"administrators": ()}), app.session
    )
    revoked.updates = app.updates
    await revoked.click("confirm")
    await revoked.text("/admin")
    assert not await jobs(app)


async def test_opening_another_form_cancels_the_unconfirmed_direct_message(app):
    await preview(app)
    confirmation = app.button_data("confirm")
    await app.text("/admin")
    await app.click("interface")
    await app.click("faq")
    await app.click("confirm", data=confirmation)
    assert not await jobs(app)


async def test_worker_starts_explicitly_retains_failures_and_stops_cleanly():
    delivery = AsyncMock()
    delivery.tick.side_effect = [RuntimeError("Synthetic"), None]
    worker = DirectMessageWorker(delivery)
    assert worker.task is None
    sleep = asyncio.sleep
    completed = asyncio.Event()

    async def pause(_seconds):
        if delivery.tick.await_count >= 2:
            completed.set()
        await sleep(0.001)

    with patch("sui_bot.jobs.periodic.asyncio.sleep", pause):
        await worker.start()
        with pytest.raises(RuntimeError, match="already running"):
            await worker.start()
        await asyncio.wait_for(completed.wait(), 1)
        await worker.stop()
    assert worker.task is None
    assert delivery.tick.await_count >= 2
    await worker.stop()
