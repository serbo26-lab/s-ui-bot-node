"""Actual history publication, restart recovery, authorization and actor serialization."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.support.media import album
from sui_bot.support.models import Actor
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication.publisher import HistoryPublisher
from sui_bot.telegram.support.publication.worker import PublicationWorker
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication


@pytest.fixture
def application(publication):
    clock = SimpleNamespace(now=NOW)
    allowed, administrators = {100, 900}, {900}
    locks = ActorLocks()

    def build():
        return HistoryPublisher(
            publication.bot,
            publication.publisher,
            publication.views,
            publication.support,
            locks,
            allowed.__contains__,
            administrators.__contains__,
            clock=lambda: clock.now,
        )

    return SimpleNamespace(
        backend=publication,
        clock=clock,
        allowed=allowed,
        administrators=administrators,
        locks=locks,
        build=build,
        publisher=build(),
    )


async def show(application, receipt=None, *, actor=ADMIN):
    backend = application.backend
    receipt = receipt or backend.receipt
    return await application.publisher.show(actor, HistoryParams(ticket_id=receipt.ticket_id), 10)


async def media_ticket(application):
    parts = tuple(
        Attachment(
            "photo",
            f"synthetic-photo-{index}",
            RichText("#a", (Entity("hashtag", 0, 2),)),
        )
        for index in range(10)
    )
    return await application.backend.support.create(
        Actor(101), "Media", album(parts), source_key="media", now=NOW
    )


async def test_native_history_completes_in_the_same_card_without_duplicate_new_sends(application):
    row = await show(application)
    assert row.phase == "complete"
    assert row.shown_message_id == 10
    assert await application.backend.support.unseen(ADMIN, row.ticket_id) == 0
    calls = application.backend.bot.await_args_list
    assert [call.args[0].__api_method__ for call in calls] == [
        "editMessageText",
        "editMessageReplyMarkup",
    ]
    await application.publisher.tick()
    assert len(calls) == len(application.backend.bot.await_args_list)


async def test_explicit_native_rejection_publishes_complete_fallback_before_deleting_the_old_ui(
    application,
):
    backend = application.backend

    async def reject_native(method):
        if method.__api_method__ == "editMessageText" and method.rich_message is not None:
            raise TelegramBadRequest(method, "Synthetic native rejection")
        return await backend.transport(method)

    backend.bot.side_effect = reject_native
    row = await show(application)
    assert row.phase == "complete"
    assert row.shown_message_id != 10
    calls = [call.args[0] for call in backend.bot.await_args_list]
    assert calls[-1].__api_method__ == "deleteMessage"
    assert calls[-1].message_id == 10
    assert calls[-2].__api_method__ == "editMessageReplyMarkup"
    assert calls[-2].message_id == row.shown_message_id
    assert await backend.support.unseen(ADMIN, row.ticket_id) == 0


async def test_fallback_media_resumes_after_restart_without_resending_a_known_prefix(application):
    receipt = await media_ticket(application)
    row = await show(application, receipt)
    assert row.phase == "fallback"
    assert await application.backend.support.unseen(ADMIN, receipt.ticket_id) == 1
    prefix = [
        call.args[0].photo
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "sendPhoto"
    ]
    assert 0 < len(prefix) < 10
    restarted = application.build()
    row = await restarted.resume(row.token, budget=32)
    assert row.phase == "complete"
    photos = [
        call.args[0].photo
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "sendPhoto"
    ]
    assert photos == [f"synthetic-photo-{index}" for index in range(10)]
    assert await application.backend.support.unseen(ADMIN, receipt.ticket_id) == 0


async def test_current_role_revocation_stops_later_files_and_preserves_unseen_history(application):
    receipt = await media_ticket(application)
    backend = application.backend

    async def revoke_after_one(method):
        response = await backend.transport(method)
        if method.__api_method__ == "sendPhoto":
            application.administrators.clear()
        return response

    backend.bot.side_effect = revoke_after_one
    row = await show(application, receipt)
    assert row.phase == "abandoned"
    photos = [
        call for call in backend.bot.await_args_list if call.args[0].__api_method__ == "sendPhoto"
    ]
    assert len(photos) == 1
    assert await backend.support.unseen(ADMIN, receipt.ticket_id) == 1
    before = backend.bot.await_count
    await application.publisher.tick()
    assert backend.bot.await_count == before


async def test_fixed_target_timeout_waits_for_backoff_and_never_creates_a_new_message(application):
    backend = application.backend
    backend.bot.side_effect = TimeoutError()
    row = await show(application)
    assert row.phase == "primary"
    assert backend.bot.await_count == 1
    backend.bot.side_effect = backend.transport
    await application.publisher.tick()
    assert backend.bot.await_count == 1
    application.clock.now += timedelta(seconds=1)
    await application.publisher.tick()
    row = await application.publisher.repository.get(row.token)
    assert row.phase == "complete"
    assert all(
        call.args[0].__api_method__.startswith("editMessage")
        for call in backend.bot.await_args_list
    )


async def test_newer_navigation_binding_cannot_be_overwritten_by_recovery(application):
    backend = application.backend
    backend.bot.side_effect = TimeoutError()
    row = await show(application)
    replacement = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(replacement.token, 900, 900, 10, now=NOW)
    backend.bot.side_effect = backend.transport
    application.clock.now += timedelta(seconds=1)
    result = await application.publisher.resume(row.token)
    assert result.phase == "abandoned"
    assert backend.bot.await_count == 1
    assert await backend.support.unseen(ADMIN, row.ticket_id) == 1


async def test_cleanup_does_not_delete_a_ui_target_reused_by_another_live_view(application):
    receipt = await media_ticket(application)
    backend = application.backend
    row = await show(application, receipt)
    row = await application.publisher.resume(row.token, budget=7)
    if row.phase != "complete":
        row = await application.publisher.resume(row.token, budget=1)
    assert row.phase == "complete"
    replacement = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(replacement.token, 900, 900, 10, now=NOW)
    backend.bot.reset_mock()
    await application.publisher.resume(row.token)
    backend.bot.assert_not_awaited()


async def test_current_authorization_is_required_before_preparing_a_new_history(application):
    application.administrators.clear()
    with pytest.raises(NavigationUnavailable):
        await show(application)
    application.backend.bot.assert_not_awaited()


async def test_replacement_cleans_only_the_old_known_companions_and_preserves_the_reused_control(
    application,
):
    receipt = await media_ticket(application)
    old = await show(application, receipt)
    old = await application.publisher.resume(old.token, budget=32)
    known = await application.publisher.delivery.known(old.fallback_job)
    companions = {item.message_id for item in known if item.method.startswith("send")}
    control = old.shown_message_id
    backend = application.backend
    backend.bot.reset_mock()
    latest = await application.publisher.show(
        ADMIN, HistoryParams(ticket_id=backend.receipt.ticket_id), control
    )
    assert latest.phase == "complete"
    await application.publisher.release(old.footer_token, keep_message_id=control)
    deleted = {
        call.args[0].message_id
        for call in backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    }
    assert deleted == companions - {control}
    assert control not in deleted
    async with (
        backend.database.connect() as connection,
        connection.execute(
            "SELECT view_token FROM support_ui_artifacts WHERE actor_id=900 AND message_id=?",
            (control,),
        ) as cursor,
    ):
        assert (await cursor.fetchone())[0] == latest.token


async def test_simultaneous_release_never_takes_another_actors_lock_inside_the_current_one(
    application,
):
    first = await show(application)
    owner = await application.publisher.show(
        Actor(100), HistoryParams(ticket_id=application.backend.receipt.ticket_id), 20
    )

    async def release_with_outer_lock(actor, token):
        async with application.locks.hold(actor):
            await application.publisher.release(token)

    await asyncio.wait_for(
        asyncio.gather(
            release_with_outer_lock(900, first.token), release_with_outer_lock(100, owner.token)
        ),
        timeout=8,
    )
    deletions = [
        (call.args[0].chat_id, call.args[0].message_id)
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    ]
    assert set(deletions) == {(900, 10), (100, 20)}


async def test_publication_and_callback_work_share_the_same_actor_lock(application):
    backend = application.backend
    entered, release, callback_entered = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def slow(method):
        entered.set()
        await release.wait()
        return await backend.transport(method)

    async def callback():
        async with application.locks.hold(900):
            callback_entered.set()

    backend.bot.side_effect = slow
    publishing = asyncio.create_task(show(application))
    await entered.wait()
    action = asyncio.create_task(callback())
    await asyncio.sleep(0)
    assert not callback_entered.is_set()
    release.set()
    assert (await publishing).phase == "complete"
    await action
    assert callback_entered.is_set()


async def test_worker_is_started_explicitly_and_stops_without_leaving_a_background_task(
    application,
):
    called = asyncio.Event()

    async def tick():
        called.set()

    application.publisher.tick = tick
    worker = PublicationWorker(application.publisher)
    assert worker.task is None
    await worker.start()
    await asyncio.wait_for(called.wait(), timeout=3)
    with pytest.raises(RuntimeError):
        await worker.start()
    await worker.stop()
    assert worker.task is None
    await worker.stop()


async def test_worker_does_not_log_the_exception_body_or_lose_its_pending_work(application, caplog):
    failed = asyncio.Event()

    async def tick():
        failed.set()
        raise RuntimeError("Synthetic private diagnostic must not be logged")

    application.publisher.tick = tick
    worker = PublicationWorker(application.publisher)
    await worker.start()
    await asyncio.wait_for(failed.wait(), timeout=3)
    await worker.stop()
    assert "Synthetic private diagnostic" not in caplog.text
    assert "pending work was retained" in caplog.text


async def test_loading_card_can_cancel_partial_media_without_removing_ticket_history(application):
    receipt = await media_ticket(application)
    row = await show(application, receipt)
    loading = next(
        call.args[0]
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "editMessageText"
    )
    assert "Открываем переписку" in loading.text
    assert "Отменить просмотр" in loading.reply_markup.inline_keyboard[0][0].text
    assert loading.reply_markup.inline_keyboard[0][0].callback_data.endswith(":close")
    known = await application.publisher.delivery.known(row.fallback_job)
    sent = {item.message_id for item in known if item.method.startswith("send")}
    await application.publisher.release(row.token, close_message_id=10)
    before = application.backend.bot.await_count
    await application.publisher.tick()
    assert application.backend.bot.await_count == before
    assert (await application.publisher.repository.get(row.token)).phase == "abandoned"
    deleted = {
        call.args[0].message_id
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    }
    assert deleted == sent | {10}
    assert len(await application.backend.support.history(ADMIN, receipt.ticket_id)) == 1
    assert await application.backend.support.unseen(ADMIN, receipt.ticket_id) == 1


async def test_successful_replacement_atomically_queues_old_companion_cleanup(application):
    receipt = await media_ticket(application)
    old = await show(application, receipt)
    old = await application.publisher.resume(old.token, budget=32)
    known = await application.publisher.delivery.known(old.fallback_job)
    expected = {item.message_id for item in known if item.method.startswith("send")}
    application.backend.bot.reset_mock()
    current = await application.publisher.show(
        ADMIN,
        HistoryParams(ticket_id=application.backend.receipt.ticket_id),
        old.shown_message_id,
        replaces_token=old.footer_token,
    )
    assert current.phase == "complete"
    await application.build().tick()
    deleted = {
        call.args[0].message_id
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    }
    assert deleted == expected - {old.shown_message_id}


async def test_orphan_recovery_cleans_companions_after_crash_but_keeps_reused_footer(application):
    receipt = await media_ticket(application)
    row = await show(application, receipt)
    row = await application.publisher.resume(row.token, budget=32)
    known = await application.publisher.delivery.known(row.fallback_job)
    expected = {item.message_id for item in known if item.method.startswith("send")}
    backend = application.backend
    newer = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(newer.token, 900, 900, row.shown_message_id, now=NOW)
    backend.bot.reset_mock()
    assert await application.build().tick()
    deleted = {
        call.args[0].message_id
        for call in backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    }
    assert deleted == expected - {row.shown_message_id}


async def test_independently_active_fallback_is_not_removed_as_an_orphan(application):
    receipt = await media_ticket(application)
    row = await show(application, receipt)
    await application.publisher.resume(row.token, budget=32)
    application.backend.bot.reset_mock()
    assert await application.build().tick()
    application.backend.bot.assert_not_awaited()


async def test_completed_fallback_retires_old_loading_callbacks_and_keeps_the_final_controls(
    application,
):
    receipt = await media_ticket(application)
    row = await show(application, receipt)
    row = await application.publisher.resume(row.token, budget=32)
    navigation = application.backend.navigation
    old = callback_data(row.token, "close")
    with pytest.raises(NavigationUnavailable):
        await navigation.resolve(old, 900, 900, 10, now=NOW, administrator=True)
    final = await navigation.resolve(
        callback_data(row.footer_token, "close"),
        900,
        900,
        row.shown_message_id,
        now=NOW,
        administrator=True,
    )
    assert final.view.token == row.footer_token


async def test_unknown_fallback_send_stops_without_resending_and_preserves_unseen(application):
    receipt = await media_ticket(application)
    backend = application.backend

    async def unknown_photo(method):
        if method.__api_method__ == "sendPhoto":
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = unknown_photo
    row = await show(application, receipt)
    assert row.phase == "ambiguous"
    await application.build().tick()
    photos = [
        call for call in backend.bot.await_args_list if call.args[0].__api_method__ == "sendPhoto"
    ]
    assert len(photos) == 1
    assert await backend.support.unseen(ADMIN, receipt.ticket_id) == 1


async def test_worker_deduplicates_failure_logs_and_resets_after_a_healthy_cycle(
    application, caplog
):
    results = iter([False, False, True, False])

    async def tick():
        return next(results)

    application.publisher.tick = tick
    worker = PublicationWorker(application.publisher)
    for _ in range(4):
        await worker.cycle()
    assert len(caplog.records) == 2


async def test_recovery_continues_with_other_actors_after_an_unexpected_item_failure(application):
    backend = application.backend
    backend.bot.side_effect = TimeoutError()
    first = await show(application)
    second = await application.publisher.show(
        Actor(100),
        HistoryParams(ticket_id=backend.receipt.ticket_id),
        20,
    )
    backend.bot.side_effect = backend.transport
    application.clock.now += timedelta(seconds=1)
    resume = application.publisher.resume

    async def broken(token, **kwargs):
        if token == first.token:
            raise RuntimeError("Synthetic unavailable item")
        return await resume(token, **kwargs)

    application.publisher.resume = broken
    assert await application.publisher.tick() is False
    assert (await application.publisher.repository.get(first.token)).phase == "primary"
    assert (await application.publisher.repository.get(second.token)).phase == "complete"
