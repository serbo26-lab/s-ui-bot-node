"""Incoming native history never consumes or replaces the active one-shot input."""

import aiosqlite
import pytest
from aiogram.exceptions import TelegramRetryAfter

from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText
from sui_bot.support.album_models import AlbumSource, ExistingTicket
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.forms.refresh_store import SCOPE
from tests.support.telegram_app import Harness
from tests.test_support_browser import NOW, open_administrative
from tests.test_support_browser import browser as browser
from tests.test_support_display_modes import settle
from tests.test_support_inline_reply import input_context
from tests.test_support_notice_open import worker
from tests.test_support_notice_resolution import scalar


async def begin(browser):
    app, _, _ = browser
    await open_administrative(app)
    await app.click("ticket_0")
    card = app.session.card_id
    await app.click("reply")
    return app, card, await app.view(), await input_context(app)


async def incoming(browser, *, text="Incoming while typing", key="while-typing"):
    _, support, receipt = browser
    return await support.reply(
        Actor(100), receipt.ticket_id, Payload(RichText(text)), source_key=key, now=NOW
    )


async def test_public_reply_refreshes_the_body_and_keeps_exact_input_controls(browser):
    app, card, view, context = await begin(browser)
    _, support, receipt = browser
    original = app.session.markups[card]
    await incoming(browser)
    await worker(app).cycle()
    app.session.focus(card)
    assert app.session.markups[card] == original
    assert (await app.view()).token == view.token
    assert (await input_context(app)).id == context.id
    assert "Incoming while typing" in app.card_text(focused=True)
    assert await support.unseen(Actor(1, True), receipt.ticket_id) == 1
    assert app.button_data("help")
    await app.text("Answer after incoming refresh")
    await settle(app)
    history = await support.history(Actor(1, True), receipt.ticket_id)
    assert sum(item.body.text == "Answer after incoming refresh" for item in history) == 1
    assert await input_context(app) is None
    assert app.session.card_id == card


async def test_restart_recovers_the_selected_inline_edit_without_duplicate_history(
    browser, monkeypatch
):
    app, card, view, context = await begin(browser)
    await incoming(browser)
    inline = worker(app).publisher.inline

    async def interrupted(_job_id):
        raise RuntimeError("Synthetic crash after saving inline edit")

    monkeypatch.setattr(inline, "resume", interrupted)
    assert not await inline.tick()
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_inline_refreshes") == 1
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    await worker(restarted).cycle()
    app.session.focus(card)
    assert (await restarted.view()).token == view.token
    assert (await input_context(restarted)).id == context.id
    assert "Incoming while typing" in restarted.card_text(focused=True)
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_inline_refreshes") == 1
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_messages") == 3


@pytest.mark.parametrize("stop", ["cancelled", "expired", "revoked", "reused"])
async def test_stale_pending_edits_stop_without_overwriting_a_new_context(
    browser, monkeypatch, stop
):
    app, card, _, context = await begin(browser)
    await incoming(browser)
    inline = worker(app).publisher.inline
    original = inline.resume

    async def interrupted(_job_id):
        raise RuntimeError("Synthetic crash before inline body edit")

    monkeypatch.setattr(inline, "resume", interrupted)
    assert not await inline.tick()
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
                    "DELETE FROM navigation_messages WHERE actor_id=1 AND message_id=?", (card,)
                )
    monkeypatch.setattr(inline, "resume", original)
    before = len(app.session.calls)
    assert await inline.tick()
    assert len(app.session.calls) == before
    assert (
        await scalar(
            app.database,
            "SELECT phase FROM telegram_delivery_steps WHERE job_id="
            "(SELECT job_id FROM support_inline_refreshes)",
        )
        == "failed"
    )


async def test_delayed_revision_finishes_before_the_next_revision_and_keeps_unseen(
    browser, monkeypatch
):
    app, card, _, context = await begin(browser)
    await incoming(browser)
    inline = worker(app).publisher.inline
    original = app.session.make_request
    first = True

    async def delayed(bot, method, timeout=None):
        nonlocal first
        if first and method.__api_method__ == "editMessageText":
            first = False
            raise TelegramRetryAfter(method, "Synthetic inline delay", retry_after=1)
        return await original(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", delayed)
    assert await inline.tick()
    await incoming(browser, text="Next incoming", key="next-incoming")
    assert await inline.tick()
    assert (
        await scalar(
            app.database, "SELECT COUNT(*) FROM telegram_delivery_jobs WHERE scope='" + SCOPE + "'"
        )
        == 1
    )
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE telegram_delivery_steps SET not_before=0 WHERE job_id="
            "(SELECT job_id FROM support_inline_refreshes)"
        )
    assert await inline.tick()
    app.session.focus(card)
    assert "Next incoming" in app.card_text(focused=True)
    assert (await input_context(app)).id == context.id
    assert await browser[1].unseen(Actor(1, True), browser[2].ticket_id) == 2
    assert (
        await scalar(
            app.database, "SELECT COUNT(*) FROM telegram_delivery_jobs WHERE scope='" + SCOPE + "'"
        )
        == 2
    )


async def test_late_album_part_updates_inline_history_without_a_second_logical_notice(browser):
    app, _, receipt = browser
    albums = SupportAlbums(app.database)
    group = "synthetic-inline-album"
    await albums.begin(
        Actor(100),
        AlbumSource(100, group, 10),
        Attachment("photo", "synthetic-photo-one", RichText("One")),
        ExistingTicket(receipt.ticket_id),
        now=NOW,
    )
    app, card, view, context = await begin(browser)
    await albums.append(
        Actor(100),
        AlbumSource(100, group, 11),
        Attachment("photo", "synthetic-photo-two", RichText("Two")),
    )
    before = await scalar(app.database, "SELECT COUNT(*) FROM support_delivery_intents")
    assert await worker(app).publisher.inline.tick()
    app.session.focus(card)
    rendered = app.session.contents[card].rich_message.model_dump_json()
    assert "synthetic-photo-one" in rendered
    assert "synthetic-photo-two" in rendered
    assert (await input_context(app)).id == context.id
    assert (await app.view()).token == view.token
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_delivery_intents") == before


async def test_inline_plan_failure_rolls_back_both_cursor_and_request(browser):
    app, _, _, _ = await begin(browser)
    await incoming(browser)
    inline = worker(app).publisher.inline
    (target,) = await inline.repository.changed(now=inline.histories.clock())
    frame = await inline.histories.views.build(Actor(1, True), target.params, back=False)
    async with app.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_inline BEFORE INSERT ON support_inline_refreshes "
            "BEGIN SELECT RAISE(ABORT,'Synthetic inline rollback'); END"
        )
    now = inline.histories.clock()
    with pytest.raises(aiosqlite.IntegrityError):
        await inline.repository.enqueue(target, frame, now=now)
    assert await scalar(app.database, "SELECT COUNT(*) FROM support_inline_refreshes") == 0
    assert (
        await scalar(
            app.database, "SELECT COUNT(*) FROM telegram_delivery_jobs WHERE scope='" + SCOPE + "'"
        )
        == 0
    )
