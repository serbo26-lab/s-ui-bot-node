"""Exercise the complete administrative broadcast flow through the composed dispatcher."""

from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
from aiogram.types import Message, MessageEntity, PhotoSize, User

from sui_bot.broadcasts.results import BroadcastResults
from sui_bot.telegram.broadcasts.delivery import BroadcastDeliveries
from sui_bot.telegram.broadcasts.params import FORM
from sui_bot.users.access import AccessUnavailable
from sui_bot.users.availability import KnownUsers
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import OWNER, Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    base = await create_harness(tmp_path)
    settings = base.settings.model_copy(update={"test_users": (42,)})
    application = Harness(base.bot, base.database, settings, base.session)
    await observe(application, 42)
    try:
        yield application
    finally:
        await base.bot.session.close()


async def observe(app, identifier):
    await CustomerRepository(app.database).observe(
        TelegramIdentity(telegram_id=identifier, username=None, first_name="Example"),
        datetime.now(UTC),
    )


async def draft(app, text="Example bold", *, photo=False):
    await app.text("/admin")
    await app.click("broadcast")
    assert (await app.view()).state.route == FORM
    if photo:
        await app.feed(
            message=Message(
                message_id=app.session.counter + 1,
                date=datetime.now(UTC),
                chat={"id": 1, "type": "private"},
                from_user=OWNER,
                photo=[
                    PhotoSize(
                        file_id="photo-reference", file_unique_id="photo", width=10, height=10
                    )
                ],
                caption=text,
                caption_entities=[MessageEntity(type="bold", offset=0, length=7)],
            )
        )
    else:
        await app.text(text, entities=[MessageEntity(type="bold", offset=0, length=7)])
    # Known-only does not depend on the absent native panel in this fixture.
    assert "Не удалось проверить" in app.card_text(focused=True)
    await app.click("audience_all_known")
    assert "Получателей: 1" in app.card_text(focused=True)
    return (await app.view()).state.params["form_id"]


async def rows(app):
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT f.phase,r.telegram_id,r.delivery_job FROM broadcast_forms f "
            "JOIN broadcast_recipients r ON r.form_id=f.id"
        ) as cursor,
    ):
        return [dict(row) for row in await cursor.fetchall()]


def sent(app, recipient=42):
    return [
        method
        for method in app.session.calls
        if method.__api_method__ in {"sendMessage", "sendPhoto"} and method.chat_id == recipient
    ]


def delivery(app, *, administrator=None, allowed=None):
    async def permitted(actor):
        return app.settings.is_allowed_test_actor(actor)

    return BroadcastDeliveries(
        app.bot, app.database, administrator or app.settings.is_administrator, allowed or permitted
    )


async def test_native_preview_confirm_repeat_and_result_use_one_frozen_operation(app):
    identifier = await draft(app)
    preview = [method for method in sent(app, 1) if getattr(method, "text", None) == "Example bold"]
    assert len(preview) == 1
    assert preview[0].entities[0].type == "bold"
    assert not sent(app)
    confirmation = app.button_data("confirm")
    card = app.session.card_id
    await app.click("confirm")
    await app.click("confirm", data=confirmation)
    assert len(await rows(app)) == 1
    await delivery(app).tick()
    await delivery(app).tick()
    await app.click("refresh")
    assert app.session.card_id == card
    assert len(sent(app)) == 1
    assert sent(app)[0].text == preview[0].text
    assert sent(app)[0].entities == preview[0].entities
    assert "Отправлено полностью: 1" in app.card_text(focused=True)
    assert (await BroadcastResults(app.database).read(identifier)).sent == 1
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_photo_url_buttons_replace_clear_and_old_controls_cannot_send_new_draft(app):
    await draft(app, photo=True)
    old = app.button_data("confirm")
    await app.click("buttons")
    await app.text("Bad | https://")
    assert "Не принято" in app.card_text()
    await app.text("Website | https://example.test\nChat | tg://resolve?domain=example")
    preview = sent(app, 1)[-1]
    assert preview.__api_method__ == "sendPhoto"
    assert preview.caption_entities[0].type == "bold"
    assert len(preview.reply_markup.inline_keyboard) == 2
    await app.click("confirm", data=old)
    assert not await rows(app)
    await app.click("clear_buttons")
    assert sent(app, 1)[-1].reply_markup is None
    await app.click("body")
    await app.text("Replacement message")
    await app.click("confirm")
    await delivery(app).tick()
    assert sent(app)[0].__api_method__ == "sendMessage"
    assert sent(app)[0].text == "Replacement message"
    assert sent(app)[0].reply_markup is None


async def test_changed_audience_requires_another_review_and_unavailable_source_cannot_confirm(app):
    await draft(app)
    await observe(app, 43)
    await app.click("confirm")
    assert not await rows(app)
    assert "Состав получателей изменился" in app.session.calls[-1].text
    await app.click("refresh")
    assert "Получателей: 2" in app.card_text(focused=True)
    with patch.object(KnownUsers, "read", side_effect=AccessUnavailable()):
        await app.click("confirm")
    assert "Не удалось проверить" in app.session.calls[-1].text
    assert not await rows(app)
    await app.click("confirm")
    await delivery(app).tick()
    result = await BroadcastResults(app.database).read((await app.view()).state.params["form_id"])
    assert result.sent == 1
    assert result.skipped == 1
    assert not sent(app, 43)


async def test_cancel_other_feature_role_loss_and_foreign_callbacks_keep_recipients_empty(app):
    await draft(app)
    confirmation = app.button_data("confirm")
    await app.click("confirm", actor=User(id=42, first_name="Other", is_bot=False))
    assert not await rows(app)
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
    await app.click("confirm", data=confirmation)
    assert not await rows(app)
    await draft(app)
    await app.text("/admin")
    await app.click("direct_message")
    async with (
        app.database.connect() as connection,
        connection.execute("SELECT feature FROM input_contexts WHERE actor_id=1") as cursor,
    ):
        assert (await cursor.fetchone())[0] == "admin.direct_message"
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT phase FROM broadcast_forms ORDER BY rowid DESC LIMIT 1"
        ) as cursor,
    ):
        assert (await cursor.fetchone())[0] == "cancelled"
    assert not await rows(app)


async def test_restart_recovers_preview_and_confirmed_send_without_repeating_messages(app):
    identifier = await draft(app)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("confirm")
    assert (await rows(app))[0]["phase"] == "saved"
    await delivery(restarted).tick()
    again = Harness(app.bot, app.database, app.settings, app.session)
    again.updates = restarted.updates
    await delivery(again).tick()
    await again.click("refresh")
    assert len(sent(app)) == 1
    assert (await BroadcastResults(app.database).read(identifier)).sent == 1


@pytest.mark.parametrize("kind,field", [("forbidden", "failed"), ("network", "uncertain")])
async def test_terminal_failures_and_unknown_outcomes_are_not_resent(app, kind, field):
    identifier = await draft(app)
    await app.click("confirm")
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage" and method.chat_id == 42:
            app.session.calls.append(method)
            error = TelegramForbiddenError if kind == "forbidden" else TelegramNetworkError
            raise error(method=method, message="Synthetic result")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await delivery(app).tick()
        await delivery(app).tick()
    assert len(sent(app)) == 1
    assert getattr(await BroadcastResults(app.database).read(identifier), field) == 1
    await app.click("refresh")
    assert len(sent(app)) == 1


async def test_revoked_sender_and_new_administrator_recipient_are_skipped_before_api_entry(app):
    identifier = await draft(app)
    await app.click("confirm")
    await delivery(app, administrator=lambda actor: actor == 42).tick()
    assert not sent(app)
    assert (await BroadcastResults(app.database).read(identifier)).skipped == 1
