"""Actual notification publisher uses current roles and known delivery receipts."""

from datetime import timedelta

from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.notices.models import CLEANUP
from sui_bot.telegram.support.notices.publisher import NoticePublisher
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application


def publisher(application):
    return NoticePublisher(application.publisher, lambda: application.administrators)


async def pending(notices):
    rows = await notices.repository.pending(now=NOW)
    assert len(rows) == 1
    return rows[0]


async def public_reply(application, key):
    return await application.backend.support.reply(
        Actor(100),
        application.backend.receipt.ticket_id,
        Payload(RichText("Public continuation")),
        source_key=key,
        now=NOW,
    )


async def current(notices, actor=900):
    async with (
        notices.repository.database.connect() as connection,
        connection.execute(
            "SELECT id FROM support_notices WHERE phase='current' AND actor_id=?", (actor,)
        ) as cursor,
    ):
        identifier = (await cursor.fetchone())[0]
    return await notices.repository.get(identifier)


async def test_real_publisher_sends_a_notice_with_confirmed_controls_without_opening_history(
    application,
):
    notices = publisher(application)
    assert await notices.tick()
    row = await current(notices)
    assert row.message_id is not None
    calls = [call.args[0] for call in application.backend.bot.await_args_list]
    assert [call.__api_method__ for call in calls] == ["sendMessage", "editMessageReplyMarkup"]
    assert "Новое сообщение" in calls[0].text
    assert "Public body" not in calls[0].text
    assert calls[0].reply_markup is None
    assert calls[1].message_id == row.message_id
    assert any(
        button.text == "Открыть обращение"
        for line in calls[1].reply_markup.inline_keyboard
        for button in line
    )
    assert await application.backend.support.unseen(ADMIN, row.ticket_id) == 1
    assert await application.publisher.repository.pending(now=NOW) == ()
    assert await notices.tick()
    assert application.backend.bot.await_count == 2


async def test_new_public_reply_always_sends_a_new_notice_even_with_displayed_history(application):
    notices = publisher(application)
    assert await notices.tick()
    first = await current(notices)
    from sui_bot.telegram.support.params import HistoryParams

    await application.publisher.show(ADMIN, HistoryParams(ticket_id=first.ticket_id), 10)
    await public_reply(application, "new-after-history")
    before = application.backend.bot.await_count
    assert await notices.tick()
    second = await current(notices)
    assert second.id != first.id
    assert (await notices.repository.get(first.id)).phase == "superseded"
    calls = [
        call.args[0].__api_method__ for call in application.backend.bot.await_args_list[before:]
    ]
    assert "sendMessage" in calls
    assert "editMessageText" not in calls
    assert await application.backend.support.unseen(ADMIN, second.ticket_id) == 1
    assert await notices.tick()
    deletions = [
        call.args[0].message_id
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    ]
    assert first.message_id in deletions
    assert second.message_id not in deletions


async def test_unknown_new_send_never_replaces_the_old_notice_or_retries_after_restart(application):
    notices = publisher(application)
    await notices.tick()
    first = await current(notices)
    await public_reply(application, "unknown-send")
    application.backend.bot.side_effect = TimeoutError()
    assert await notices.tick()
    assert (await current(notices)).id == first.id
    assert (await notices.repository.get(first.id)).cleanup_job is None
    before = application.backend.bot.await_count
    restarted = publisher(application)
    assert await restarted.tick()
    assert application.backend.bot.await_count == before
    async with (
        notices.repository.database.connect() as connection,
        connection.execute("SELECT phase FROM support_notices ORDER BY id") as cursor,
    ):
        assert [row[0] for row in await cursor.fetchall()] == ["current", "ambiguous"]


async def test_role_revocation_stops_prepared_work_and_reconciles_an_expired_unknown_send(
    application,
):
    notices = publisher(application)
    assert await notices.resolve()
    row = await pending(notices)
    claim = await application.publisher.delivery.claim(row.send_job, now=NOW)
    assert claim is not None
    application.administrators.clear()
    application.clock.now = NOW + timedelta(minutes=3)
    stopped = await notices.resume(row.id)
    assert stopped.phase == "ambiguous"
    assert application.backend.bot.await_count == 0


async def test_access_denial_before_api_entry_stops_the_ready_notice(application):
    notices = publisher(application)
    await notices.resolve()
    row = await pending(notices)
    application.allowed.clear()
    assert (await notices.resume(row.id)).phase == "stopped"
    assert application.backend.bot.await_count == 0
    assert await notices.repository.pending(now=NOW) == ()


async def test_an_expired_prepared_context_does_not_send_new_content(application):
    notices = publisher(application)
    await notices.resolve()
    row = await pending(notices)
    application.clock.now = NOW + timedelta(days=8)
    assert (await notices.resume(row.id)).phase == "stopped"
    assert application.backend.bot.await_count == 0


async def test_administrator_sender_is_excluded_but_another_current_administrator_receives_notice(
    application,
):
    backend = application.backend
    application.allowed.add(901)
    application.administrators.add(901)
    # Resolve the fixture's initial event before creating the sender-owned ticket.
    notices = publisher(application)
    await notices.tick()
    receipt = await backend.support.create(
        Actor(900),
        "Own customer question",
        Payload(RichText("Own public question")),
        source_key="own-notice",
        now=NOW,
    )
    before = backend.bot.await_count
    assert await notices.tick()
    recipients = [
        call.args[0].chat_id
        for call in backend.bot.await_args_list[before:]
        if call.args[0].__api_method__ == "sendMessage"
    ]
    assert recipients == [901]
    async with (
        backend.database.connect() as connection,
        connection.execute(
            "SELECT actor_id,requires_admin FROM support_notices WHERE ticket_id=?",
            (receipt.ticket_id,),
        ) as cursor,
    ):
        assert [tuple(row) for row in await cursor.fetchall()] == [(901, 1)]


async def test_private_note_sends_nothing_and_auto_close_notifies_only_its_owner(application):
    notices = publisher(application)
    await notices.tick()
    backend = application.backend
    before = backend.bot.await_count
    await backend.support.reply(
        ADMIN,
        backend.receipt.ticket_id,
        Payload(RichText("Private note")),
        source_key="note",
        note=True,
        now=NOW,
    )
    assert await notices.tick()
    assert backend.bot.await_count == before
    await backend.support.reply(
        ADMIN,
        backend.receipt.ticket_id,
        Payload(RichText("Public answer")),
        source_key="answer",
        now=NOW,
    )
    await notices.tick()
    application.clock.now = NOW + timedelta(hours=48)
    await backend.support.auto_close(now=application.clock.now)
    before = backend.bot.await_count
    await notices.tick()
    messages = [
        call.args[0]
        for call in backend.bot.await_args_list[before:]
        if call.args[0].__api_method__ == "sendMessage"
    ]
    assert len(messages) == 1
    assert messages[0].chat_id == 100
    assert "закрыто автоматически" in messages[0].text
    assert (await current(notices, 100)).requires_admin is False


async def test_notice_cleanup_cannot_touch_a_target_reused_by_another_current_view(application):
    notices = publisher(application)
    await notices.tick()
    old = await current(notices)
    await public_reply(application, "replacement")
    await notices.resolve()
    row = await pending(notices)
    await notices.resume(row.id)
    replacement = await application.backend.navigation.create(
        900, 900, ViewState(route="example"), now=NOW
    )
    await application.backend.navigation.bind(replacement.token, 900, 900, old.message_id, now=NOW)
    before = application.backend.bot.await_count
    assert await notices.cleanup()
    assert application.backend.bot.await_count == before
    assert await application.publisher.delivery.due(CLEANUP, now=NOW) == ()
