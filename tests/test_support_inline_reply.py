"""Reply controls preserve the exact history, input source and known UI ownership."""

from datetime import UTC, datetime

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.types import Chat, Message, PhotoSize

from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.support.forms.store import FEATURE, cancel_context, find
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.support.forms.controls import SCOPE
from sui_bot.telegram.support.forms.views import FormViews
from sui_bot.telegram.support.params import HistoryParams
from tests.support.history_fallback import unsupported_card
from tests.support.telegram_app import OWNER, Harness, next_message_date
from tests.test_support_browser import NOW, open_administrative
from tests.test_support_browser import browser as browser
from tests.test_support_display_modes import settle
from tests.test_support_message_workflow import photo


def sender(app):
    return app.dispatcher.startup.handlers[0].callback.__self__.before_tick.__self__


async def input_context(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    return await inputs.current(1, now=NOW)


async def delayed_controls(app, monkeypatch):
    controls = sender(app).controls

    async def interrupted(_job_id):
        raise RuntimeError("Synthetic crash after saving controls, before delivery")

    monkeypatch.setattr(controls.runner, "next", interrupted)
    with pytest.raises(RuntimeError):
        await app.click("reply")
    context = await input_context(app)
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT j.id FROM telegram_delivery_jobs j WHERE j.scope=?", (SCOPE,)
        ) as cursor,
    ):
        job_id = (await cursor.fetchone())[0]
    return context, job_id


@pytest.mark.parametrize("kind", ["reply", "note"])
async def test_inline_input_changes_only_controls_and_help_does_not_consume_the_form(browser, kind):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    card, text = app.session.card_id, app.card_text(focused=True)
    before = len(app.session.calls)
    await app.click(kind)
    assert app.session.card_id == card
    assert app.card_text(focused=True) == text
    calls = app.session.calls[before:]
    assert [call.__api_method__ for call in calls] == [
        "editMessageReplyMarkup",
        "answerCallbackQuery",
    ]
    view = await app.view()
    assert view.state.params["inline"] is True
    context = await input_context(app)
    await app.click("help")
    assert (await input_context(app)).id == context.id
    assert app.session.calls[-1].show_alert is True
    await app.click("close")
    assert await input_context(app) is None
    assert app.session.card_id == card
    assert (await app.view()).state.route == "admin.support.history"
    assert app.button_data("reply")
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 2
    assert not any(
        call.__api_method__ == "deleteMessage" and call.message_id == card
        for call in app.session.calls
    )


async def test_plain_reply_updates_the_same_card_once_and_preserves_native_entities(browser):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    card = app.session.card_id
    before = len(app.session.calls)
    await app.click("reply")
    await app.text("Formatted answer", entities=[{"type": "bold", "offset": 0, "length": 9}])
    await settle(app)
    assert app.session.card_id == card
    assert await input_context(app) is None
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert history[-1].body.entities == (Entity("bold", 0, 9),)
    assert history[-1].body.text == "Formatted answer"
    assert app.button_data("reply")
    notices = [call for call in app.session.calls[before:] if call.__api_method__ == "sendMessage"]
    assert all("Новое сообщение" in call.text for call in notices)


async def test_invalid_note_media_keeps_history_and_shows_only_an_inline_hint(browser):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    text = app.card_text(focused=True)
    await app.click("note")
    before = len(app.session.calls)
    await photo(app, None, 1)
    assert app.card_text(focused=True) == text
    assert await input_context(app) is not None
    assert any(
        "не принят" in button.text for row in app.session.markup.inline_keyboard for button in row
    )
    assert [call.__api_method__ for call in app.session.calls[before:]] == [
        "editMessageReplyMarkup"
    ]
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 2


async def test_crash_before_markup_recovers_after_restart_and_accepts_one_reply(
    browser, monkeypatch
):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    card = app.session.card_id
    context, job_id = await delayed_controls(app, monkeypatch)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await sender(restarted).tick()
    assert (await DeliveryRepository(app.database).get(job_id)).phase == "done"
    assert app.session.card_id == card
    assert restarted.button_data("help")
    assert (await input_context(restarted)).id == context.id
    await restarted.text("Reply after control recovery")
    await settle(restarted)
    assert app.session.card_id == card
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert sum(item.body.text == "Reply after control recovery" for item in history) == 1
    assert await input_context(restarted) is None


@pytest.mark.parametrize("stop", ["revoked", "cancelled", "expired", "navigation_expired"])
async def test_obsolete_controls_are_discarded_without_repeated_background_work(
    browser, monkeypatch, stop
):
    app, _, _ = browser
    await open_administrative(app)
    await app.click("ticket_0")
    context, job_id = await delayed_controls(app, monkeypatch)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    if stop == "revoked":
        object.__setattr__(app.settings, "administrators", (900,))
    else:
        async with app.database.transaction() as connection:
            if stop == "cancelled":
                await connection.execute(
                    "UPDATE support_forms SET phase='cancelled' WHERE id=?", (context.reference,)
                )
            elif stop == "expired":
                await connection.execute(
                    "UPDATE support_forms SET expires_at=created_at+1 WHERE id=?",
                    (context.reference,),
                )
            else:
                await connection.execute(
                    "UPDATE navigation_views SET expires_at=created_at+1 "
                    "WHERE token=(SELECT prompt_token FROM support_form_ui WHERE form_id=?)",
                    (context.reference,),
                )
    before = len(app.session.calls)
    assert await sender(restarted).controls.tick()
    assert (await DeliveryRepository(app.database).get(job_id)).phase == "failed"
    assert await DeliveryRepository(app.database).due(SCOPE, now=NOW) == ()
    assert len(app.session.calls) == before


async def test_an_unrelated_newer_card_is_not_replaced_by_a_saved_inline_reply(
    browser, monkeypatch
):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    await app.click("reply")
    presenter = sender(app)
    original = presenter._begin

    async def interrupted(_intent):
        raise RuntimeError("Synthetic saved reply before presentation")

    monkeypatch.setattr(presenter, "_begin", interrupted)
    with pytest.raises(RuntimeError):
        await app.text("Already saved inline answer")
    # Replace the exact known card through another real administrative screen.
    old = await app.view()
    screen = await presenter.histories.views.build(
        Actor(1, True), HistoryParams(ticket_id=receipt.ticket_id), back=False
    )
    await presenter.histories.screens.show(
        1,
        screen.controls,
        now=NOW,
        message_id=old.message_id,
        requires_admin=True,
        administrator=True,
    )
    monkeypatch.setattr(presenter, "_begin", original)
    before = len(app.session.calls)
    assert await presenter.tick()
    assert len(app.session.calls) == before
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 3


@pytest.mark.parametrize("administrative", [False, True])
async def test_own_public_reply_keeps_entry_scope_without_becoming_an_administrator_reply(
    browser, administrative
):
    app, support, _ = browser
    own = await support.create(
        Actor(1),
        "Own inline question",
        Payload(RichText("Own public")),
        source_key="own-inline",
        now=NOW,
    )
    await support.reply(
        Actor(900, True),
        own.ticket_id,
        Payload(RichText("Private owner note")),
        source_key="own-private",
        note=True,
        now=NOW,
    )
    if administrative:
        await open_administrative(app)
    else:
        await app.text("/support")
    await app.click("ticket_0")
    assert ("Private owner note" in app.card_text(focused=True)) is administrative
    card = app.session.card_id
    await app.click("reply")
    assert (await app.view()).requires_admin is administrative
    await app.text("Own public inline reply")
    await settle(app)
    assert app.session.card_id == card
    assert (await app.view()).requires_admin is administrative
    assert ("Private owner note" in app.card_text(focused=True)) is administrative
    history = await support.history(Actor(1), own.ticket_id)
    assert history[-1].sender_role == "user"
    assert (await support.get(Actor(1), own.ticket_id)).last_admin_reply_at is None


async def test_ordinary_companions_survive_inline_input_and_an_unfinished_replacement(browser):
    app, _, _ = browser
    await open_administrative(app)
    with unsupported_card():
        await app.click("ticket_0")
    await settle(app)
    before = len(app.session.calls)
    card = app.session.card_id
    await app.click("reply")
    await settle(app)
    assert not any(call.__api_method__ == "deleteMessage" for call in app.session.calls[before:])
    transport = app.session.make_request

    async def limited(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage":
            raise TelegramRetryAfter(method, "Synthetic limit", retry_after=600)
        return await transport(bot, method, timeout)

    app.session.make_request = limited
    with unsupported_card():
        await app.click("close")
    assert await input_context(app) is None
    await sender(app).histories.tick()
    assert app.session.card_id == card
    assert not any(call.__api_method__ == "deleteMessage" for call in app.session.calls[before:])


async def test_controls_cannot_be_queued_after_administrator_access_is_revoked(browser):
    app, _, _ = browser
    await open_administrative(app)
    await app.click("ticket_0")
    await app.click("reply")
    controls = sender(app).controls
    context = await input_context(app)
    async with app.database.connect() as connection:
        saved_form = await find(connection, context.reference, Actor(1, True), NOW)
    screen = await FormViews(sender(app).histories.views.copy).build(saved_form, inline=True)
    object.__setattr__(app.settings, "administrators", (900,))
    with pytest.raises(NavigationUnavailable):
        await controls.show(saved_form, screen)


async def test_staff_reply_needs_delivered_controls_even_after_transport_interruption(
    browser, monkeypatch
):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    context, _job_id = await delayed_controls(app, monkeypatch)
    await app.text("Draft while the send mode is unconfirmed")
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert len(history) == 2
    assert (await input_context(app)).id == context.id
    assert "не отправлено" in app.card_text()
    fresh = Harness(app.bot, app.database, app.settings, app.session)
    fresh.updates = app.updates
    await sender(fresh).controls.tick()
    await fresh.text("Approved public answer")
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert len(history) == 3
    assert history[-1].body.text == "Approved public answer"


async def quoted_message(app, card_id=None, *, date=None, group=None):
    chat = Chat(id=1, type="private")
    app.session.counter += 1
    await app.feed(
        message=Message(
            message_id=app.session.counter,
            date=date or next_message_date(),
            chat=chat,
            from_user=OWNER,
            text="Private draft" if not group else None,
            photo=[PhotoSize(file_id="example", file_unique_id="unique", width=80, height=80)]
            if group
            else None,
            media_group_id=group,
            reply_to_message=Message(message_id=card_id, date=NOW, chat=chat, text="Card")
            if card_id
            else None,
        )
    )


@pytest.mark.parametrize("group", [None, "draft-album"])
async def test_old_note_card_cannot_route_a_reply_or_album_to_a_second_customer(browser, group):
    app, support, receipt = browser
    other = await support.create(
        Actor(101),
        "Different question",
        Payload(RichText("Question")),
        source_key="other-2",
        now=datetime.now(UTC),
    )
    await open_administrative(app)
    await app.click("ticket_1")
    note = app.session.card_id
    await app.click("note")
    await open_administrative(app)
    await app.click("ticket_0")
    reply = app.session.card_id
    assert reply != note
    await app.click("reply")
    assert app.session.markups[note] is None
    active = await input_context(app)
    await quoted_message(app, note, group=group)
    assert "не отправлено" in app.card_text()
    if group:
        await quoted_message(app, group=group)
    assert (await input_context(app)).id == active.id
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 1
    assert len(await support.history(Actor(101), other.ticket_id)) == 1
    await quoted_message(app, reply)
    assert len(await support.history(Actor(101), other.ticket_id)) == 2


async def test_message_queued_before_keyboard_delivery_is_rejected_after_restart(
    browser, monkeypatch
):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    context, _ = await delayed_controls(app, monkeypatch)
    draft_time = datetime.now(UTC).replace(microsecond=0)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await sender(restarted).controls.tick()
    await quoted_message(restarted, date=draft_time)
    assert "не отправлено" in restarted.card_text()
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 1
    assert (await input_context(restarted)).id == context.id


async def test_rejected_note_album_cannot_become_a_public_reply_after_switch(browser):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    await app.click("note")
    await photo(app, "rejected", 1)
    await app.click("close")
    await app.click("reply")
    active = await input_context(app)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await photo(restarted, "rejected", 2)
    assert (await input_context(restarted)).id == active.id
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 1
    await restarted.text("Public message")
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 2


async def test_uncertain_note_retirement_cannot_arm_a_public_send(browser):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    note = app.session.card_id
    await app.click("note")
    await open_administrative(app)
    await app.click("ticket_0")
    assert app.session.card_id != note
    transport = app.session.make_request

    async def delayed(bot, method, timeout=None):
        if method.__api_method__ == "editMessageReplyMarkup" and method.message_id == note:
            raise TelegramRetryAfter(method, "Synthetic limit", retry_after=1)
        return await transport(bot, method, timeout)

    app.session.make_request = delayed
    await app.click("reply")
    assert "Ответ клиенту пока выключен" in app.session.calls[-1].text
    await app.text("Private draft")
    history = await support.history(Actor(100), receipt.ticket_id)
    assert len(history) == 1
    app.session.make_request = transport
    await open_administrative(app)
    await app.click("ticket_0")
    await app.click("reply")
    assert app.session.markups[note] is None
    await app.text("Public answer")
    history = await support.history(Actor(100), receipt.ticket_id)
    assert len(history) == 2
    assert history[-1].body.text == "Public answer"


@pytest.mark.parametrize("editable", [True, False])
async def test_saved_note_with_failed_refresh_keeps_public_input_safe(browser, editable):
    app, support, receipt = browser
    await open_administrative(app)
    await app.click("ticket_0")
    note = app.session.card_id
    await app.click("note")
    transport = app.session.make_request

    async def blocked(bot, method, timeout=None):
        if method.__api_method__.startswith("editMessage") and method.message_id == note:
            raise TelegramBadRequest(method, "Bad Request: message can't be edited")
        return await transport(bot, method, timeout)

    app.session.make_request = blocked
    await app.text("Internal discussion")
    assert app.session.markups[note] is not None
    assert len(await support.history(Actor(100), receipt.ticket_id)) == 1
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 3
    if editable:
        app.session.make_request = transport
    await open_administrative(app)
    await app.click("ticket_0")
    await app.click("reply")
    assert (app.session.markups[note] is None) == editable
    await app.text("New text")
    history = await support.history(Actor(100), receipt.ticket_id)
    assert len(history) == (2 if editable else 1)
    assert all(entry.body.text != "Internal discussion" for entry in history)
