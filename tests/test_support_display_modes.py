"""Automatic Telegram fallback uses the same durable, scoped publication and return paths."""

import pytest
from pydantic import ValidationError

from sui_bot.content.models import Entity, RichText
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.params import HistoryParams
from tests.support.history_fallback import unsupported_card
from tests.support.telegram_app import Harness
from tests.test_support_browser import NOW, open_administrative
from tests.test_support_browser import browser as browser
from tests.test_support_publication import ADMIN
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application
from tests.test_support_publisher import media_ticket


def sent_text(calls):
    return "\n".join(call.text or "" for call in calls if call.__api_method__ == "sendMessage")


def has_native(calls):
    return any(getattr(call, "rich_message", None) is not None for call in calls)


async def settle(app):
    worker = app.dispatcher.startup.handlers[0].callback.__self__
    focused = app.session.card_id
    for _ in range(16):
        await worker.cycle()
        if not await worker.publisher.repository.pending(now=worker.publisher.clock()):
            async with (
                app.database.connect() as connection,
                connection.execute(
                    "SELECT 1 FROM navigation_messages WHERE actor_id=1 AND message_id=?",
                    (focused,),
                ) as cursor,
            ):
                if await cursor.fetchone() is not None:
                    app.session.focus(focused)
            return
    raise AssertionError("Synthetic history did not finish its bounded delivery plan")


@pytest.mark.parametrize("administrative", [False, True])
async def test_fallback_uses_complete_ordinary_messages_and_preserves_role_scope(
    browser, administrative
):
    app, support, receipt = browser
    if administrative:
        await open_administrative(app)
    else:
        receipt = await support.create(
            Actor(1),
            "Own question",
            Payload(RichText("Own public body")),
            source_key="own-mode-test",
            now=NOW,
        )
        await support.reply(
            Actor(900, True),
            receipt.ticket_id,
            Payload(RichText("Hidden owner note")),
            source_key="own-mode-note",
            note=True,
            now=NOW,
        )
        await app.text("/support")
    directory = (await app.view()).state.params
    before = len(app.session.calls)
    with unsupported_card():
        await app.click("ticket_0")
    assert not {"ordinary", "native"} & (await app.view()).state.actions.keys()
    calls = app.session.calls[before:]
    assert not has_native(calls)
    assert (await app.view()).state.params["presentation"] == "native"
    body = sent_text(calls)
    assert ("Public question" if administrative else "Own public body") in body
    assert ("Private note" in body) is administrative
    assert "Hidden owner note" not in body
    assert (await app.view()).requires_admin is administrative
    await app.click("directory")
    assert (await app.view()).state.params == directory


async def test_ordinary_paging_latest_restart_and_native_return_keep_source_and_cleanup(browser):
    app, support, receipt = browser
    for index in range(15):
        await support.reply(
            Actor(100),
            receipt.ticket_id,
            Payload(RichText(f"Complete message {index:02d}")),
            source_key=f"mode-page-{index}",
            now=NOW,
        )
    await open_administrative(app)
    await app.click("filter_open")
    directory = (await app.view()).state.params
    with unsupported_card():
        await app.click("ticket_0")
    await settle(app)
    before = len(app.session.calls)
    with unsupported_card():
        await app.click("older")
    await settle(app)
    assert "Complete message 00" in sent_text(app.session.calls[before:])
    assert "Complete message 14" not in sent_text(app.session.calls[before:])
    restart = Harness(app.bot, app.database, app.settings, app.session)
    restart.updates = app.updates
    before = len(app.session.calls)
    with unsupported_card():
        await restart.click("latest")
    await settle(restart)
    assert not has_native(app.session.calls[before:])
    assert "Complete message 14" in sent_text(app.session.calls[before:])
    assert (await restart.view()).state.params["presentation"] == "native"
    footer = app.session.card_id
    stale = restart.button_data("refresh")
    before = len(app.session.calls)
    await restart.click("refresh")
    await settle(restart)
    calls = app.session.calls[before:]
    assert has_native(calls)
    assert app.session.card_id == footer
    assert (await restart.view()).state.params["presentation"] == "native"
    assert "Complete message 14" in restart.card_text()
    assert any(call.__api_method__ == "deleteMessage" for call in calls)
    assert all(
        call.message_id != footer for call in calls if call.__api_method__ == "deleteMessage"
    )
    before = len(app.session.calls)
    await restart.click("refresh", data=stale, message_id=footer)
    assert len(app.session.calls) == before + 1
    assert app.session.calls[-1].show_alert is True
    await restart.click("directory")
    assert (await restart.view()).state.params == directory


async def test_reply_fallback_then_cancelled_lifecycle_retries_card(browser):
    app, support, receipt = browser
    await open_administrative(app)
    with unsupported_card():
        await app.click("ticket_0")
    await app.click("reply")
    before = len(app.session.calls)
    with unsupported_card():
        await app.text("New complete public reply")
    assert not has_native(app.session.calls[before:])
    assert "New complete public reply" in sent_text(app.session.calls[before:])
    assert (await app.view()).state.params["presentation"] == "native"
    await app.click("close_ticket")
    await app.click("back")
    assert (await app.view()).state.params["presentation"] == "native"
    assert (await support.get(Actor(1, True), receipt.ticket_id)).status == "answered"
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert sum(item.body.text == "New complete public reply" for item in history) == 1


async def test_all_five_media_keep_original_references_captions_and_entities_in_ordinary_mode(
    application,
):
    backend = application.backend
    caption = RichText("🌐 Complete caption", (Entity("bold", 3, 8),))
    expected = {}
    for kind in ("photo", "document", "video", "audio", "voice"):
        reference = f"synthetic-{kind}-mode"
        expected["send" + kind.title()] = reference
        await backend.support.reply(
            Actor(100),
            backend.receipt.ticket_id,
            Payload(caption, kind, reference),
            source_key="mode-" + kind,
            now=NOW,
        )
    with unsupported_card():
        row = await application.publisher.show(
            ADMIN, HistoryParams(ticket_id=backend.receipt.ticket_id), 10
        )
    for _ in range(5):
        await application.publisher.tick()
        row = await application.publisher.repository.get(row.token)
        if row.phase == "complete":
            break
    assert row.phase == "complete"
    assert row.primary_job is None
    calls = [call.args[0] for call in backend.bot.await_args_list]
    assert not has_native(calls)
    actual = [call for call in calls if call.__api_method__ in expected]
    assert len(actual) == 5
    for call in actual:
        kind = call.__api_method__[4:].lower()
        assert getattr(call, kind) == expected[call.__api_method__]
        assert call.caption == caption.text
        assert [entity.model_dump(exclude_none=True) for entity in call.caption_entities] == [
            entity.to_dict() for entity in caption.entities
        ]
    assert await backend.support.unseen(ADMIN, row.ticket_id) == 0


async def test_fallback_album_resumes_a_known_prefix_after_restart(application):
    receipt = await media_ticket(application)
    with unsupported_card():
        row = await application.publisher.show(
            ADMIN, HistoryParams(ticket_id=receipt.ticket_id), 10
        )
    assert row.phase == "fallback"
    assert row.primary_job is None
    initial = application.backend.bot.await_count
    restarted = application.build()
    for _ in range(5):
        await restarted.tick()
        row = await restarted.repository.get(row.token)
        if row.phase == "complete":
            break
    assert row.phase == "complete"
    assert application.backend.bot.await_count > initial
    photos = [
        call.args[0].photo
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "sendPhoto"
    ]
    assert photos == [f"synthetic-photo-{index}" for index in range(10)]


async def test_unknown_ordinary_send_is_not_replayed_as_native_or_another_fallback(application):
    backend = application.backend

    async def lost(method):
        if method.__api_method__ == "sendMessage":
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = lost
    with unsupported_card():
        row = await application.publisher.show(
            ADMIN, HistoryParams(ticket_id=backend.receipt.ticket_id), 10
        )
    assert row.phase == "ambiguous"
    before = backend.bot.await_count
    assert (await application.build().resume(row.token)).phase == "ambiguous"
    assert await application.publisher.tick()
    assert backend.bot.await_count == before
    assert await backend.support.unseen(ADMIN, row.ticket_id) == 1


def test_stored_history_defaults_remain_compatible_and_reject_unknown_modes():
    assert HistoryParams.model_validate({"ticket_id": 1}).presentation == "native"
    with pytest.raises(ValidationError):
        HistoryParams.model_validate({"ticket_id": 1, "presentation": "other"})
