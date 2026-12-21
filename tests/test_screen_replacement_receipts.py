"""Compact-screen confirmation protects complete history during uncertain replacements."""

import aiosqlite
import pytest
from aiogram.types import Chat, Message

from sui_bot.content.models import Entity, RichText
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.support.models import Actor
from sui_bot.telegram.screen_receipts import ScreenReceipts
from sui_bot.telegram.screens import Screen, ScreenButton
from sui_bot.telegram.support.params import HistoryParams
from tests.support.history_fallback import unsupported_card
from tests.test_support_browser import NOW, open_administrative
from tests.test_support_browser import browser as browser
from tests.test_support_display_modes import settle
from tests.test_support_notice_open import worker


def screen(*, plain=False):
    body = (
        RichText("Synthetic profile", (Entity("italic", 0, 9),)) if plain else RichText("Profile")
    )
    return Screen(
        RichText("Synthetic customer"),
        body,
        ViewState(route="admin.example.profile", actions={"refresh": {}}),
        ((ScreenButton("Refresh", "refresh"),), (ScreenButton("Back", "back"),)),
    )


async def ordinary(browser):
    app, _, _ = browser
    await open_administrative(app)
    with unsupported_card():
        await app.click("ticket_0")
    await settle(app)
    origin = await app.view()
    histories = worker(app).publisher
    publication = await histories.repository.by_view(origin.token)
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT message_id FROM support_ui_artifacts WHERE view_token=? AND message_id<>?",
            (publication.token, publication.shown_message_id),
        ) as cursor,
    ):
        companions = {row[0] for row in await cursor.fetchall()}
    assert companions
    return app, histories, origin, companions


async def publish(histories, origin, frame):
    return await histories.screens.show(
        origin.actor_id,
        frame,
        parent_token=origin.token,
        message_id=origin.message_id,
        requires_admin=True,
        administrator=True,
        now=NOW,
    )


async def pending_token(app, message_id):
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT p.view_token FROM screen_presentations p JOIN navigation_messages n "
            "ON n.active_token=p.view_token WHERE p.actor_id=1 AND p.message_id=? "
            "AND p.phase='pending'",
            (message_id,),
        ) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def phase(app, token):
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT phase FROM screen_presentations WHERE view_token=?", (token,)
        ) as cursor,
    ):
        return (await cursor.fetchone())[0]


def deleted(app):
    return {call.message_id for call in app.session.calls if call.__api_method__ == "deleteMessage"}


@pytest.mark.parametrize("plain", [False, True])
async def test_unknown_controls_keep_previous_companions_after_worker_restart(
    browser, monkeypatch, plain
):
    app, histories, origin, companions = await ordinary(browser)
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError()
        return await transport(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", lost)
    frame = screen(plain=plain)
    with pytest.raises(TimeoutError):
        await publish(histories, origin, frame)
    token = await pending_token(app, origin.message_id)
    assert token != origin.token
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions.isdisjoint(deleted(app))
    # Reconstructed repository/worker state must retain the same ownership hold.
    from tests.support.telegram_app import Harness

    restarted = Harness(app.bot, app.database, app.settings, app.session)
    await worker(restarted).cycle()
    assert companions.isdisjoint(deleted(app))
    assert await pending_token(app, origin.message_id) == token


async def test_another_uncertain_replacement_inherits_ownership_until_a_positive_screen(
    browser, monkeypatch
):
    app, histories, origin, companions = await ordinary(browser)
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError()
        return await transport(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", lost)
    frame = screen()
    for _ in range(2):
        with pytest.raises(TimeoutError):
            await publish(histories, origin, frame)
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions.isdisjoint(deleted(app))
    monkeypatch.setattr(app.session, "make_request", transport)
    confirmed = await publish(histories, origin, frame)
    assert confirmed.message_id == origin.message_id
    assert await phase(app, confirmed.token) == "complete"
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions <= deleted(app)
    assert origin.message_id not in deleted(app)
    parent = await histories.screens.navigation.parent(
        callback_data(confirmed.token, "back"),
        1,
        1,
        origin.message_id,
        now=NOW,
        administrator=True,
    )
    assert parent.state == origin.state


async def test_receipt_insert_failure_rolls_back_source_binding_before_any_network_edit(browser):
    app, histories, origin, companions = await ordinary(browser)
    async with app.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_screen BEFORE INSERT ON screen_presentations "
            "BEGIN SELECT RAISE(ABORT,'Synthetic screen failure'); END"
        )
    frame = screen()
    before = len(app.session.calls)
    with pytest.raises(aiosqlite.IntegrityError):
        await publish(histories, origin, frame)
    assert len(app.session.calls) == before
    actual = await histories.screens.navigation.resolve(
        callback_data(origin.token, "refresh"),
        1,
        1,
        origin.message_id,
        now=NOW,
        administrator=True,
    )
    assert actual.view.token == origin.token
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions.isdisjoint(deleted(app))


@pytest.mark.parametrize(
    "wrong",
    [
        "body_chat",
        "body_message",
        "body_boolean",
        "controls_chat",
        "controls_message",
        "controls_boolean",
    ],
)
async def test_mismatched_message_acknowledgement_cannot_confirm_cleanup(
    browser, monkeypatch, wrong
):
    app, histories, origin, companions = await ordinary(browser)
    transport = app.session.make_request
    selected = "editMessageText" if wrong.startswith("body") else "editMessageReplyMarkup"

    async def mismatched(bot, method, timeout=None):
        if method.__api_method__ == selected:
            if wrong.endswith("boolean"):
                return True
            return Message(
                message_id=origin.message_id + 1
                if wrong.endswith("message")
                else origin.message_id,
                date=NOW,
                chat=Chat(id=2 if wrong.endswith("chat") else 1, type="private"),
            )
        return await transport(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", mismatched)
    frame = screen()
    with pytest.raises(ValueError):
        await publish(histories, origin, frame)
    assert await pending_token(app, origin.message_id)
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions.isdisjoint(deleted(app))


async def test_later_source_reuse_rejects_an_old_completion_receipt(browser):
    app, histories, origin, _ = await ordinary(browser)
    frame = screen()
    prepared = await histories.screens.prepare(
        1, frame, parent_token=origin.token, requires_admin=True, administrator=True, now=NOW
    )
    receipts = ScreenReceipts(app.database)
    await receipts.bind(prepared, origin.message_id, now=NOW, administrator=True)
    unrelated = await histories.screens.navigation.create(
        1, 1, ViewState(route="example.other"), now=NOW
    )
    await histories.screens.navigation.bind(unrelated.token, 1, 1, origin.message_id, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await receipts.complete(prepared, origin.message_id, now=NOW)


@pytest.mark.parametrize("expired_lease", [False, True])
async def test_protected_cleanup_is_filtered_before_the_batch_limit_but_expired_work_reconciles(
    browser, monkeypatch, expired_lease
):
    app, histories, origin, companions = await ordinary(browser)
    old = await histories.repository.by_view(origin.token)
    await histories.artifacts.release(old.token, keep=origin.message_id, now=NOW)
    (first,) = await histories.artifacts.pending(now=NOW, limit=1)
    if expired_lease:
        await histories.delivery.claim(first.cleanup_job, now=NOW)
        async with app.database.transaction() as connection:
            await connection.execute(
                "UPDATE telegram_delivery_steps SET lease_until=0 WHERE job_id=?",
                (first.cleanup_job,),
            )
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError()
        return await transport(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", lost)
    frame = screen()
    with pytest.raises(TimeoutError):
        await publish(histories, origin, frame)
    monkeypatch.setattr(app.session, "make_request", transport)
    other = await histories.show(Actor(1, True), HistoryParams(ticket_id=old.ticket_id), 500)
    await histories.screens.navigation.close(
        callback_data(other.token, "close"), 1, 1, 500, now=NOW, administrator=True
    )
    await histories.artifacts.release(other.token, keep=None, now=NOW)
    (selected,) = await histories.artifacts.pending(now=NOW, limit=1)
    assert selected.message_id == (first.message_id if expired_lease else 500)
    await histories.clean_artifacts()
    assert 500 in deleted(app)
    assert companions.isdisjoint(deleted(app))
    assert await histories.artifacts.pending(now=NOW, limit=1) == ()
    assert (await histories.delivery.get(first.cleanup_job)).phase == "ready"


async def test_uncertain_compact_to_history_to_compact_keeps_the_same_original_ownership(
    browser, monkeypatch
):
    app, histories, origin, companions = await ordinary(browser)
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError()
        return await transport(bot, method, timeout)

    monkeypatch.setattr(app.session, "make_request", lost)
    frame = screen()
    with pytest.raises(TimeoutError):
        await publish(histories, origin, frame)
    compact = await pending_token(app, origin.message_id)
    resume = histories.resume

    async def interrupted(_token):
        raise RuntimeError("Synthetic crash after choosing a history replacement")

    monkeypatch.setattr(histories, "resume", interrupted)
    params = HistoryParams.model_validate(origin.state.params)
    actor = Actor(1, True)
    with pytest.raises(RuntimeError):
        await histories.show(
            actor,
            params,
            origin.message_id,
            replaces_token=compact,
            parent_token=origin.token,
        )
    await histories.artifacts.queue_orphans(now=NOW)
    await histories.clean_artifacts()
    assert companions.isdisjoint(deleted(app))
    monkeypatch.setattr(histories, "resume", resume)
    monkeypatch.setattr(app.session, "make_request", transport)
    await publish(histories, origin, frame)
    await histories.tick()
    assert companions <= deleted(app)
    assert origin.message_id not in deleted(app)
