"""Automatic native edits keep unseen state and select one durable replacement."""

import json
from contextlib import nullcontext

import aiosqlite
import pytest
from aiogram.exceptions import TelegramBadRequest

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.support.album_models import AlbumSource, ExistingTicket
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication.refresh import HistoryRefreshSource, changed
from sui_bot.telegram.support.publication.refresh_checks import skip
from tests.support.history_fallback import unsupported_card
from tests.test_support_notice_resolution import scalar
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application
from tests.test_support_publisher import show


async def incoming(application, *, body=None, key="incoming"):
    backend = application.backend
    return await backend.support.reply(
        Actor(100),
        backend.receipt.ticket_id,
        Payload(body or RichText("Fresh public answer")),
        source_key=key,
        now=NOW,
    )


async def test_native_incoming_refresh_preserves_unseen_and_explicit_latest_marks_it_shown(
    application,
):
    first = await show(application)
    await incoming(application)
    assert await application.publisher.tick()
    backend = application.backend
    assert await backend.support.unseen(ADMIN, first.ticket_id) == 1
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 2
    assert await changed(backend.navigation, now=NOW) == ()
    calls = [call.args[0] for call in backend.bot.await_args_list]
    assert {call.__api_method__ for call in calls} == {"editMessageText", "editMessageReplyMarkup"}
    assert "Fresh public answer" in calls[-2].rich_message.model_dump_json()
    assert calls[-2].message_id == first.original_message_id
    assert await application.publisher.tick()
    assert backend.bot.await_count == len(calls)
    await show(application)
    assert await backend.support.unseen(ADMIN, first.ticket_id) == 0


async def test_late_album_refresh_retains_exact_rendered_references_without_marking_seen(
    application,
):
    backend = application.backend
    albums = SupportAlbums(backend.database)
    receipt = await albums.begin(
        Actor(100),
        AlbumSource(100, "synthetic-refresh-album", 10),
        Attachment("photo", "synthetic-photo-one", RichText("One")),
        ExistingTicket(backend.receipt.ticket_id),
        now=NOW,
    )
    await show(application, receipt)
    await albums.append(
        Actor(100),
        AlbumSource(100, "synthetic-refresh-album", 11),
        Attachment("photo", "synthetic-photo-two", RichText("Two")),
    )
    assert await application.publisher.tick()
    assert await backend.support.unseen(ADMIN, receipt.ticket_id) == 1
    async with (
        backend.database.connect() as connection,
        connection.execute(
            "SELECT displayed_json,mark_seen FROM support_presentations "
            "WHERE refresh_source_token IS NOT NULL"
        ) as cursor,
    ):
        row = await cursor.fetchone()
    assert json.loads(row[0])[-1] == [receipt.message_id, 2]
    assert row[1] == 0
    assert await changed(backend.navigation, now=NOW) == ()


@pytest.mark.parametrize("presentation", ["ordinary", "unsupported"])
async def test_ordinary_or_unsupported_content_keeps_existing_history_intact(
    application, presentation
):
    backend = application.backend
    params = HistoryParams(
        ticket_id=backend.receipt.ticket_id,
        presentation="ordinary" if presentation == "ordinary" else "native",
    )
    with unsupported_card() if presentation == "ordinary" else nullcontext():
        await application.publisher.show(ADMIN, params, 10)
    value = RichText("#synthetic", (Entity("hashtag", 0, 10),))
    await incoming(application, body=value)
    before = backend.bot.await_count
    assert await application.publisher.tick()
    assert backend.bot.await_count == before
    assert await backend.support.unseen(ADMIN, backend.receipt.ticket_id) == 1
    assert await changed(backend.navigation, now=NOW) == ()


async def test_known_rejection_does_not_send_an_unsolicited_ordinary_replacement(application):
    await show(application)
    await incoming(application)
    backend = application.backend

    async def rejected(method):
        raise TelegramBadRequest(method, "Synthetic refresh rejection")

    backend.bot.side_effect = rejected
    before = backend.bot.await_count
    assert await application.publisher.tick()
    calls = [call.args[0].__api_method__ for call in backend.bot.await_args_list[before:]]
    assert calls == ["editMessageText"]
    assert await backend.support.unseen(ADMIN, backend.receipt.ticket_id) == 1
    assert await changed(backend.navigation, now=NOW) == ()


async def test_refresh_selection_rolls_back_jobs_and_binding_together(application):
    first = await show(application)
    await incoming(application)
    backend = application.backend
    async with backend.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_refresh BEFORE UPDATE OF refresh_source_token "
            "ON support_presentations BEGIN SELECT RAISE(ABORT,'Synthetic refresh failure'); END"
        )
    params = HistoryParams(ticket_id=first.ticket_id)
    with pytest.raises(aiosqlite.IntegrityError):
        await application.publisher.show(
            ADMIN, params, 10, source=HistoryRefreshSource(first.token), mark_seen=False
        )
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 1
    assert await scalar(backend.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 2
    assert (
        await scalar(backend.database, "SELECT active_token FROM navigation_messages")
        == first.token
    )


async def test_refresh_cannot_take_over_an_unrelated_newer_card(application):
    first = await show(application)
    await incoming(application)
    backend = application.backend
    other = await backend.navigation.create(900, 900, ViewState(route="test.other"), now=NOW)
    await backend.navigation.bind(other.token, 900, 900, 10, now=NOW)
    params = HistoryParams(ticket_id=first.ticket_id)
    with pytest.raises(NavigationUnavailable):
        await application.publisher.show(
            ADMIN, params, 10, source=HistoryRefreshSource(first.token), mark_seen=False
        )
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 1
    assert (
        await scalar(backend.database, "SELECT active_token FROM navigation_messages")
        == other.token
    )


async def test_restart_resumes_the_selected_refresh_without_creating_another_plan(
    application, monkeypatch
):
    await show(application)
    await incoming(application)
    original = application.publisher.resume

    async def stopped(_token, **_kwargs):
        raise RuntimeError("Synthetic crash after refresh selection")

    monkeypatch.setattr(application.publisher, "resume", stopped)
    assert not await application.publisher.tick()
    backend = application.backend
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 2
    monkeypatch.setattr(application.publisher, "resume", original)
    restarted = application.build()
    assert await restarted.tick()
    assert await restarted.tick()
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 2
    assert await backend.support.unseen(ADMIN, backend.receipt.ticket_id) == 1


async def test_revoked_role_and_owner_scope_do_not_expose_private_history(application):
    backend = application.backend
    first = await show(application, actor=Actor(100))
    await backend.support.reply(
        ADMIN,
        first.ticket_id,
        Payload(RichText("ADMIN PRIVATE")),
        source_key="note",
        note=True,
        now=NOW,
    )
    assert await application.publisher.tick()
    methods = [call.args[0] for call in backend.bot.await_args_list]
    assert all("ADMIN PRIVATE" not in call.model_dump_json() for call in methods)
    await show(application)
    await incoming(application)
    application.administrators.clear()
    before = backend.bot.await_count
    assert await application.publisher.tick()
    new = [call.args[0] for call in backend.bot.await_args_list[before:]]
    assert all(call.chat_id == 100 for call in new)


async def test_skipped_first_source_leaves_the_next_bounded_batch_available(application):
    backend = application.backend
    await show(application)
    await incoming(application)
    second = await backend.support.create(
        Actor(101),
        "Next synthetic question",
        Payload(RichText("Next body")),
        source_key="next-question",
        now=NOW,
    )
    await application.publisher.show(ADMIN, HistoryParams(ticket_id=second.ticket_id), 20)
    await backend.support.reply(
        Actor(101),
        second.ticket_id,
        Payload(RichText("Next incoming")),
        source_key="next-message",
        now=NOW,
    )
    (first,) = await changed(backend.navigation, now=NOW, limit=1)
    await skip(backend.database, first.token, first.revision, now=NOW)
    (following,) = await changed(backend.navigation, now=NOW, limit=1)
    assert following.token != first.token
    assert await backend.support.unseen(ADMIN, backend.receipt.ticket_id) == 1
