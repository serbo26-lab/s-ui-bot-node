"""Read actual SQLite ticket history through the composed Telegram dispatcher."""

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import User

from sui_bot.content.models import RichText
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from tests.support.telegram_app import NOW, Harness, create_harness


@pytest.fixture
async def browser(tmp_path):
    app = await create_harness(tmp_path)
    support = SupportRepository(app.database)
    receipt = await support.create(
        Actor(100),
        "Synthetic question",
        Payload(RichText("Public question")),
        source_key="synthetic-question",
        now=NOW,
    )
    await support.reply(
        Actor(1, True),
        receipt.ticket_id,
        Payload(RichText("Private note")),
        source_key="synthetic-note",
        note=True,
        now=NOW,
    )
    return app, support, receipt


async def open_administrative(app):
    await app.text("/admin")
    await app.click("support")


async def test_shared_admin_home_opens_real_support_and_restores_the_same_source(browser):
    app, support, receipt = browser
    await open_administrative(app)
    source = app.session.card_id
    directory = await app.view()
    assert "Synthetic question" not in app.card_text()
    await app.click("ticket_0")
    assert "Public question" in app.card_text()
    assert "Private note" in app.card_text()
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 0
    assert app.session.card_id == source
    await app.click("directory")
    assert (await app.view()).state.params == directory.state.params
    assert "Synthetic question" not in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
    assert app.button_data("support")
    await app.click("interface")
    assert app.button_data("faq")
    await app.click("back")
    assert app.button_data("support")
    assert app.session.card_id == source


async def test_owner_view_filters_private_notes_even_when_the_owner_is_an_administrator(browser):
    app, support, receipt = browser
    own = await support.create(
        Actor(1),
        "Owner question",
        Payload(RichText("Own public message")),
        source_key="own-question",
        now=NOW,
    )
    await support.reply(
        Actor(900, True),
        own.ticket_id,
        Payload(RichText("Hidden owner note")),
        source_key="own-note",
        note=True,
        now=NOW,
    )
    await app.text("/support")
    actions = (await app.view()).state.actions
    assert "ticket_0" in actions
    assert "ticket_1" not in actions
    await app.click("ticket_0")
    assert "Own public message" in app.card_text()
    assert "Hidden owner note" not in app.card_text()
    assert "Public question" not in app.card_text()
    assert (await app.view()).requires_admin is False
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 1


async def test_empty_owner_menu_and_sql_label_use_the_real_directory(browser):
    app, _, _ = browser
    await app.text("💬 Поддержка")
    assert (await app.view()).state.route == "support.directory"
    assert "Расскажите, что случилось" in app.card_text()
    assert app.button_data("create")
    assert app.button_data("filter_all")
    assert "Демонстрационный диалог" not in app.card_text()


async def test_history_back_survives_dispatcher_reconstruction(browser):
    app, _, _ = browser
    await open_administrative(app)
    await app.click("filter_open")
    expected = (await app.view()).state.params
    await app.click("ticket_0")
    restart = Harness(app.bot, app.database, app.settings, app.session)
    restart.updates = app.updates
    keyboard = [b.callback_data for row in app.session.markup.inline_keyboard for b in row]
    assert not any(value and value.endswith(":back") for value in keyboard)
    await restart.click("directory")
    assert (await restart.view()).state.params == expected
    assert restart.session.card_id == app.session.card_id


async def test_close_removes_the_view_and_preserves_ticket_messages(browser):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    old = app.session.card_id
    source = app.button_data("refresh")
    await app.click("close")
    deletions = [call for call in app.session.calls if call.__api_method__ == "deleteMessage"]
    assert deletions[-1].message_id == old
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 2
    await app.click("refresh", data=source, message_id=old)
    assert app.session.calls[-1].__api_method__ == "answerCallbackQuery"
    assert app.session.calls[-1].show_alert is True


async def test_stale_callbacks_and_foreign_actor_cannot_read_another_ticket(browser):
    app, support, receipt = browser
    await open_administrative(app)
    source = app.button_data("ticket_0")
    await app.click("refresh")
    calls = len(app.session.calls)
    await app.click("ticket_0", data=source)
    assert len(app.session.calls) == calls + 1
    stranger = User(id=2, is_bot=False, first_name="Synthetic stranger")
    await app.click("ticket_0", actor=stranger)
    assert app.session.calls[-1].__api_method__ == "answerCallbackQuery"
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 1


async def test_current_administrator_revocation_stops_an_existing_history_callback(browser):
    app, support, receipt = browser
    await open_administrative(app)
    data = app.button_data("ticket_0")
    object.__setattr__(app.settings, "administrators", (900,))
    before = len(app.session.calls)
    await app.click("ticket_0", data=data)
    assert len(app.session.calls) == before + 1
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 1


async def test_explicit_native_rejection_keeps_complete_text_and_return_navigation(browser):
    app, support, receipt = browser
    await open_administrative(app)
    transport = app.session.make_request

    async def fallback(bot, method, timeout=None):
        if method.__api_method__ == "editMessageText" and method.rich_message is not None:
            raise TelegramBadRequest(method, "Synthetic unsupported native content")
        return await transport(bot, method, timeout)

    app.session.make_request = fallback
    original = app.session.card_id
    await app.click("ticket_0")
    sent = [call.text for call in app.session.calls if call.__api_method__ == "sendMessage"]
    assert any("Public question" in text for text in sent)
    assert any("Private note" in text for text in sent)
    assert app.session.card_id != original
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 0
    await app.click("directory")
    assert (await app.view()).state.route == "admin.support.directory"


async def test_older_and_latest_preserve_chronological_whole_message_history(browser):
    app, support, receipt = browser
    for index in range(15):
        await support.reply(
            Actor(100),
            receipt.ticket_id,
            Payload(RichText(f"Message {index:02d}")),
            source_key=f"continuation-{index}",
            now=NOW,
        )
    await open_administrative(app)
    await app.click("ticket_0")
    assert "Message 14" in app.card_text()
    assert "Message 00" not in app.card_text()
    await app.click("older")
    assert "Public question" in app.card_text()
    assert "Message 00" in app.card_text()
    assert "Message 14" not in app.card_text()
    await app.click("latest")
    assert "Message 14" in app.card_text()


async def test_composition_has_explicit_worker_lifecycle_without_starting_it(browser):
    app, _, _ = browser
    start = app.dispatcher.startup.handlers[0].callback
    worker = start.__self__
    assert worker.task is None
    await app.dispatcher.emit_startup()
    assert worker.task is not None
    await app.dispatcher.emit_shutdown()
    assert worker.task is None


async def test_support_home_returns_to_the_real_keyboard_without_prior_start(browser):
    app, _, _ = browser
    await app.text("/support")
    before = len(app.session.calls)
    await app.click("close")
    prompts = [call for call in app.session.calls[before:] if call.__api_method__ == "sendMessage"]
    assert len(prompts) == 1
    assert prompts[0].reply_markup.keyboard
    assert "Выберите раздел" in prompts[0].text


async def test_long_customer_thread_first_page_and_back_after_new_reply(browser):
    app, support, _ = browser
    owner = Actor(1)
    staff = Actor(900, True)
    ticket = await support.create(
        owner, "Topic", Payload(RichText("Question")), source_key="long-question", now=NOW
    )
    for n in range(1, 27):
        await support.reply(
            staff if n % 2 else owner,
            ticket.ticket_id,
            Payload(RichText(f"line-{n:02d}")),
            source_key=f"long-{n}",
            now=NOW,
        )
    await support.reply(
        staff,
        ticket.ticket_id,
        Payload(RichText("Not for owner")),
        source_key="internal-only",
        note=True,
        now=NOW,
    )
    await app.text("/support")
    await app.click("ticket_0")
    for number, lo, hi in ((1, 15, 26), (2, 3, 14), (3, 1, 2)):
        if number > 1:
            await app.click("older")
        text = app.card_text()
        assert f"(стр. {number})" in text
        assert "Not for owner" not in text
        assert text.index(f"line-{lo:02d}") < text.index(f"line-{hi:02d}")
        assert text.count("line-") == hi - lo + 1
    assert "older" not in (await app.view()).state.actions
    await app.click("back")
    assert "(стр. 2)" in app.card_text()
    await support.reply(
        staff,
        ticket.ticket_id,
        Payload(RichText("Fresh answer")),
        source_key="later-reply",
        now=NOW,
    )
    await app.click("latest")
    assert "(стр. 1)" in app.card_text()
    assert "Fresh answer" in app.card_text()
    assert "Not for owner" not in app.card_text()
    assert "line-15" not in app.card_text()
    await app.click("older")
    assert "line-15" in app.card_text()
    await app.click("directory")
    assert app.button_data("ticket_0")
