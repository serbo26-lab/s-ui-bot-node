"""Known complete presentation precedes exact display receipts and UI cleanup."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.types import Chat, Message

from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.support.album_models import AlbumSource, NewTicket
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.history import HistoryViews
from sui_bot.telegram.support.params import HistoryParams
from sui_bot.telegram.support.publication.repository import PresentationRepository

NOW = datetime(2026, 12, 12, tzinfo=UTC)
OWNER, ADMIN = Actor(100), Actor(900, True)


@pytest.fixture
async def publication(tmp_path):
    database = Database(tmp_path / "publication.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    resources = json.loads(
        (Path(__file__).parents[1] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await content.seed({key: RichText(value["text"]) for key, value in resources.items()})
    support = SupportRepository(database)
    receipt = await support.create(
        OWNER, "Synthetic help", Payload(RichText("Public body")), source_key="first", now=NOW
    )
    bot, counter = AsyncMock(spec=Bot), [100]

    async def transport(method):
        name = method.__api_method__
        if name == "deleteMessage":
            return True
        if name.startswith("editMessage"):
            identifier = method.message_id
        else:
            counter[0] += 1
            identifier = counter[0]
        return Message(
            message_id=identifier, date=NOW, chat=Chat(id=method.chat_id, type="private")
        )

    bot.side_effect = transport
    navigation = NavigationRepository(database)
    delivery = DeliveryRepository(database)
    runner = DeliveryRunner(bot, delivery, AsyncMock(return_value=True), clock=lambda: NOW)
    return SimpleNamespace(
        database=database,
        support=support,
        receipt=receipt,
        publisher=ScreenPublisher(bot, navigation),
        navigation=navigation,
        views=HistoryViews(support, SupportCopy(content)),
        repository=PresentationRepository(database),
        delivery=delivery,
        runner=runner,
        bot=bot,
        transport=transport,
    )


async def prepared(publication, receipt=None):
    receipt = receipt or publication.receipt
    frame = await publication.views.build(
        ADMIN, HistoryParams(ticket_id=receipt.ticket_id), back=False
    )
    kwargs = {"now": NOW, "requires_admin": True, "administrator": True}
    view = await publication.publisher.prepare(900, frame.controls, **kwargs)
    footer = await publication.publisher.prepare(900, frame.controls, **kwargs)
    return view, footer, frame


async def begin(publication, *, receipt=None):
    view, footer, frame = await prepared(publication, receipt)
    row = await publication.repository.begin(view, footer, frame, 10, "History controls", now=NOW)
    await publication.navigation.bind(view.token, 900, 900, 10, now=NOW, administrator=True)
    return row, view, footer, frame


async def finish_job(publication, job_id):
    for _ in range(128):
        result = await publication.runner.next(job_id)
        if result.phase in {"done", "failed", "ambiguous"}:
            return result
    raise AssertionError("Synthetic delivery plan did not converge")


async def reject_native(publication, row):
    async def rejected(method):
        raise TelegramBadRequest(method, "Synthetic native rejection")

    publication.bot.side_effect = rejected
    result = await finish_job(publication, row.primary_job)
    assert result.outcome_code == "bad_request"
    publication.bot.side_effect = publication.transport
    return await publication.repository.move(row.token, "fallback")


async def fallback_ready(publication):
    row, view, footer, frame = await begin(publication)
    await reject_native(publication, row)
    assert (await finish_job(publication, row.fallback_job)).phase == "done"
    known = await publication.delivery.known(row.fallback_job)
    identifier = known[-1].message_id
    return row, view, footer, frame, identifier


async def test_queue_and_partial_delivery_do_not_mark_history_shown(publication):
    row, view, _, _ = await begin(publication)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    first = await publication.runner.next(row.primary_job)
    assert first.completed_steps == 1
    assert first.phase == "ready"
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1


async def test_complete_native_publication_keeps_known_card_id_and_does_not_run_fallback(
    publication,
):
    row, view, _, _ = await begin(publication)
    assert (await finish_job(publication, row.primary_job)).phase == "done"
    complete = await publication.repository.complete(ADMIN, view, now=NOW)
    assert complete.phase == "complete"
    assert complete.shown_message_id == 10
    assert complete.cleanup_job is None
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 0
    skipped = await publication.delivery.get(row.fallback_job)
    assert skipped.completed_steps == 0
    assert skipped.phase == "failed"
    assert skipped.outcome_code == "not_selected"
    assert await publication.repository.complete(ADMIN, view, now=NOW) == complete
    assert len(publication.bot.await_args_list) == 2


async def test_fallback_requires_confirmed_footer_binding_and_controls_before_display_receipts(
    publication,
):
    row, view, footer, _, identifier = await fallback_ready(publication)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1
    with pytest.raises(NavigationUnavailable):
        await publication.repository.controls(view, identifier, now=NOW)
    await publication.navigation.bind(
        footer.token, 900, 900, identifier, now=NOW, administrator=True
    )
    controls = await publication.repository.controls(view, identifier, now=NOW)
    assert controls.phase == "controls"
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    assert (await finish_job(publication, controls.controls_job)).phase == "done"
    complete = await publication.repository.complete(ADMIN, view, now=NOW)
    assert complete.shown_message_id == identifier
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 0
    assert complete.cleanup_job is not None
    assert not any(
        call.args[0].__api_method__ == "deleteMessage" for call in publication.bot.await_args_list
    )
    assert (await finish_job(publication, complete.cleanup_job)).phase == "done"
    assert publication.bot.await_args.args[0].message_id == 10


async def test_pending_or_wrong_footer_cannot_receive_controls(publication):
    row, view, _, _ = await begin(publication)
    await reject_native(publication, row)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.controls(view, 100, now=NOW)
    await finish_job(publication, row.fallback_job)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.controls(view, 999, now=NOW)
    assert (await publication.repository.get(row.token)).phase == "fallback"


async def test_superseded_view_cannot_record_a_known_old_page_as_current_presentation(publication):
    row, view, _, _ = await begin(publication)
    await finish_job(publication, row.primary_job)
    replacement = await publication.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await publication.navigation.bind(replacement.token, 900, 900, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1


async def test_another_actor_cannot_complete_a_publication_on_behalf_of_the_view_owner(publication):
    _, view, _, _ = await begin(publication)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(OWNER, view, now=NOW)
    revoked = Actor(900)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(revoked, view, now=NOW)


async def test_ambiguous_fallback_retains_unshown_history_and_does_not_queue_ui_deletion(
    publication,
):
    row, view, _, _ = await begin(publication)
    await reject_native(publication, row)
    await publication.runner.next(row.fallback_job)

    async def timed_out(method):
        raise TelegramNetworkError(method, "Synthetic network failure")

    publication.bot.side_effect = timed_out
    assert (await finish_job(publication, row.fallback_job)).phase == "ambiguous"
    current = await publication.repository.move(row.token, "ambiguous")
    assert current.cleanup_job is None
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1


async def test_primary_unknown_outcome_cannot_start_a_second_representation(publication):
    row, _, _, _ = await begin(publication)
    with pytest.raises(NavigationUnavailable):
        await publication.repository.move(row.token, "fallback")
    assert (await publication.delivery.get(row.primary_job)).phase == "ready"
    assert (await publication.delivery.get(row.fallback_job)).completed_steps == 0


async def test_late_album_revision_is_not_cleared_by_the_earlier_frozen_presentation(publication):
    albums = SupportAlbums(publication.database)
    receipt = await albums.begin(
        Actor(101),
        AlbumSource(101, "synthetic-group", 10),
        Attachment("photo", "synthetic-photo-one", RichText("One")),
        NewTicket("Album"),
        now=NOW,
    )
    row, view, _, _ = await begin(publication, receipt=receipt)
    await albums.append(
        Actor(101),
        AlbumSource(101, "synthetic-group", 11),
        Attachment("photo", "synthetic-photo-two", RichText("Two")),
    )
    await finish_job(publication, row.primary_job)
    await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.support.unseen(ADMIN, receipt.ticket_id) == 1


async def test_row_insert_failure_rolls_back_both_delivery_plans(publication):
    view, footer, frame = await prepared(publication)
    async with publication.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_publication BEFORE INSERT ON support_presentations "
            "BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await publication.repository.begin(view, footer, frame, 10, "History", now=NOW)
    async with (
        publication.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM telegram_delivery_jobs") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


async def test_abandoned_complete_delivery_does_not_become_a_display_receipt(publication):
    row, view, _, _ = await begin(publication)
    await finish_job(publication, row.primary_job)
    await publication.repository.move(row.token, "abandoned")
    with pytest.raises(NavigationUnavailable):
        await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 1


async def test_navigation_expiry_can_be_purged_without_erasing_publication_proof(publication):
    row, view, _, _ = await begin(publication)
    await finish_job(publication, row.primary_job)
    complete = await publication.repository.complete(ADMIN, view, now=NOW)
    assert await publication.navigation.purge(now=NOW + timedelta(days=8)) == 2
    assert await publication.repository.get(row.token) == complete
    assert await publication.support.unseen(ADMIN, row.ticket_id) == 0
