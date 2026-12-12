"""Use actual composed callbacks to convert a known notice into complete history."""

import aiosqlite
import pytest
from aiogram.types import User

from sui_bot.content.models import Entity, RichText
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from tests.support.telegram_app import NOW, create_harness
from tests.test_support_browser import open_administrative
from tests.test_support_display_modes import settle
from tests.test_support_inline_reply import input_context
from tests.test_support_notice_resolution import scalar


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


def worker(app):
    return app.dispatcher.startup.handlers[0].callback.__self__


async def arriving_notice(app):
    await worker(app).cycle()
    available = [
        identifier
        for identifier, markup in app.session.markups.items()
        if markup is not None
        and any(
            button.callback_data and button.callback_data.endswith(":open")
            for row in markup.inline_keyboard
            for button in row
        )
    ]
    app.session.focus(max(available))


async def foreign(app, *, styled=False):
    support = SupportRepository(app.database)
    body = (
        RichText("#synthetic", (Entity("hashtag", 0, 10),))
        if styled
        else RichText("Public question")
    )
    receipt = await support.create(
        Actor(100), "Synthetic notice question", Payload(body), source_key="notice-open", now=NOW
    )
    await support.reply(
        Actor(1, True),
        receipt.ticket_id,
        Payload(RichText("ADMIN ONLY NOTE")),
        source_key="private",
        note=True,
        now=NOW,
    )
    return support, receipt


async def test_open_converts_the_known_notice_and_returns_to_a_real_directory(app):
    support, receipt = await foreign(app)
    await arriving_notice(app)
    notice = app.session.card_id
    stale = app.button_data("open")
    await app.click("open")
    assert app.session.card_id == notice
    assert (await app.view()).state.route == "admin.support.history"
    assert "Public question" in app.card_text()
    assert "ADMIN ONLY NOTE" in app.card_text()
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 0
    await app.click("directory")
    assert (await app.view()).state.route == "admin.support.directory"
    assert app.session.card_id == notice
    before = len(app.session.calls)
    await app.click("open", data=stale, message_id=notice)
    assert len(app.session.calls) == before + 1
    assert app.session.calls[-1].show_alert is True
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 1


async def test_owner_notice_does_not_inherit_the_recipients_global_administrator_role(app):
    support = SupportRepository(app.database)
    receipt = await support.create(
        Actor(1),
        "Own customer question",
        Payload(RichText("Own public")),
        source_key="own-notice",
        now=NOW,
    )
    await support.reply(
        Actor(900, True),
        receipt.ticket_id,
        Payload(RichText("HIDDEN OWNER NOTE")),
        source_key="note",
        note=True,
        now=NOW,
    )
    await support.reply(
        Actor(900, True),
        receipt.ticket_id,
        Payload(RichText("Public staff answer")),
        source_key="answer",
        now=NOW,
    )
    await arriving_notice(app)
    assert (await app.view()).requires_admin is False
    await app.click("open")
    assert (await app.view()).requires_admin is False
    assert "Public staff answer" in app.card_text()
    assert "HIDDEN OWNER NOTE" not in app.card_text()
    assert "ADMIN ONLY NOTE" not in app.card_text()


async def test_open_replaces_the_prior_history_only_after_ack_and_preserves_its_filtered_source(
    app,
):
    support, receipt = await foreign(app)
    await open_administrative(app)
    await app.click("filter_open")
    expected = (await app.view()).state.params
    await app.click("ticket_0")
    old = app.session.card_id
    stale = app.button_data("refresh")
    await support.reply(
        Actor(100),
        receipt.ticket_id,
        Payload(RichText("New public continuation")),
        source_key="continuation",
        now=NOW,
    )
    await arriving_notice(app)
    notice = app.session.card_id
    assert notice != old
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 1
    await app.click("open")
    await settle(app)
    assert app.session.card_id == notice
    assert "New public continuation" in app.card_text()
    deleted = [
        call.message_id for call in app.session.calls if call.__api_method__ == "deleteMessage"
    ]
    assert old in deleted
    assert notice not in deleted
    await app.click("directory")
    assert (await app.view()).state.params == expected
    await app.click("refresh", data=stale, message_id=old)
    assert app.session.calls[-1].show_alert is True


async def test_unknown_ordinary_open_never_creates_a_second_history_plan_after_restart(app):
    support, receipt = await foreign(app, styled=True)
    await arriving_notice(app)
    notice, data = app.session.card_id, app.button_data("open")
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage":
            raise TimeoutError()
        return await transport(bot, method, timeout)

    app.session.make_request = lost
    await app.click("open")
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 1
    assert (
        await scalar(
            app.database, "SELECT COUNT(*) FROM support_presentations WHERE phase='ambiguous'"
        )
        == 1
    )
    from tests.support.telegram_app import Harness

    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    before = len(app.session.calls)
    await worker(restarted).cycle()
    assert len(app.session.calls) == before
    await restarted.click("open", data=data, message_id=notice)
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 1
    assert len(await support.history(Actor(1, True), receipt.ticket_id)) == 2


async def test_failed_open_link_rolls_back_the_plan_and_keeps_the_notice_usable(app):
    await foreign(app)
    await arriving_notice(app)
    notice, data = app.session.card_id, app.button_data("open")
    async with app.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_notice_open BEFORE UPDATE OF publication_token "
            "ON support_notices BEGIN SELECT RAISE(ABORT,'Synthetic link failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await app.click("open")
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 0
    assert (await app.view()).state.route == "admin.support.notice"
    async with app.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_notice_open")
    await app.click("open", data=data, message_id=notice)
    assert (await app.view()).state.route == "admin.support.history"
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 1


async def test_another_authorized_administrator_cannot_use_the_notice_recipient_context(app):
    await foreign(app)
    await arriving_notice(app)
    notice, data = app.session.card_id, app.button_data("open")
    object.__setattr__(app.settings, "administrators", (1, 2))
    before = len(app.session.calls)
    await app.click(
        "open",
        data=data,
        message_id=notice,
        actor=User(id=2, is_bot=False, first_name="Other admin"),
    )
    assert len(app.session.calls) == before + 1
    assert app.session.calls[-1].show_alert is True
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_presentations") == 0


async def test_closing_an_arriving_notice_does_not_cancel_an_existing_reply(app):
    support, receipt = await foreign(app)
    await open_administrative(app)
    await app.click("ticket_0")
    history = app.session.card_id
    await app.click("reply")
    context = await input_context(app)
    await arriving_notice(app)
    assert (await app.view()).state.route == "admin.support.notice"
    await app.click("close")
    assert (await input_context(app)).id == context.id
    app.session.focus(history)
    await app.text("Reply after closing an alert")
    assert await input_context(app) is None
    assert (await support.history(Actor(1, True), receipt.ticket_id))[
        -1
    ].body.text == "Reply after closing an alert"
