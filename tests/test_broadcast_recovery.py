"""Frozen recipient work retains uncertainty, preview prerequisites and exact authorization."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter

from sui_bot.broadcasts.audiences import BroadcastAudience
from sui_bot.broadcasts.forms import BroadcastForms
from sui_bot.broadcasts.models import BroadcastUnavailable
from sui_bot.broadcasts.results import BroadcastResults
from sui_bot.broadcasts.store import FEATURE, PREVIEW, cancel_context
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.broadcasts.messages import plan
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.users.access import ActiveAccessSource
from sui_bot.users.availability import KnownUsers, record
from tests.test_broadcast_ui import app as app
from tests.test_broadcast_ui import delivery, draft, rows, sent


async def test_unknown_native_preview_cannot_confirm_or_send_to_recipients(app):
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if (
            method.__api_method__ == "sendMessage"
            and method.chat_id == 1
            and method.text == "Example bold"
        ):
            app.session.calls.append(method)
            raise TelegramNetworkError(method=method, message="Synthetic preview ambiguity")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await draft(app)
    assert "confirm" not in (await app.view()).state.actions
    assert "неизвестен" in app.card_text(focused=True)
    assert not await rows(app)
    await delivery(app).tick()
    assert not sent(app)


async def test_partial_user_send_and_uncertainty_never_restart_the_complete_plan(app):
    identifier = await draft(app, text="Example " + "a" * 7000)
    await app.click("confirm")
    normal = app.session.make_request
    calls = 0

    async def transport(bot, method, timeout=None):
        nonlocal calls
        if method.__api_method__ == "sendMessage" and method.chat_id == 42:
            calls += 1
            if calls == 2:
                app.session.calls.append(method)
                raise TelegramNetworkError(method=method, message="Synthetic second-part ambiguity")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await delivery(app).tick()
        await delivery(app).tick()
        await delivery(app).tick()
    assert len(sent(app)) == 2
    result = await BroadcastResults(app.database).read(identifier)
    assert result.sent == 0
    assert result.uncertain == 1
    assert result.pending == 0
    job = await DeliveryRepository(app.database).get((await rows(app))[0]["delivery_job"])
    assert job.completed_steps == 1
    assert job.total_steps == 2


async def test_confirm_rejects_an_incomplete_preview_even_with_a_pinned_form_revision(app):
    await draft(app)
    params = (await app.view()).state.params
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE telegram_delivery_steps SET phase='ready',result_message_id=NULL "
            "WHERE job_id=(SELECT preview_job FROM broadcast_forms WHERE id=?)",
            (params["form_id"],),
        )
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    forms = BroadcastForms(
        inputs,
        BroadcastAudience(
            ActiveAccessSource(None, CatalogMarkers(app.database), None),
            KnownUsers(app.database),
            app.settings.is_administrator,
        ),
        plan,
        delivery(app).queue,
        app.settings.is_administrator,
    )
    with pytest.raises(BroadcastUnavailable):
        await forms.confirm(
            params["form_id"], 1, params["revision"], app.updates + 1, now=datetime.now(UTC)
        )
    assert not await rows(app)


async def test_confirmation_result_edit_failure_preserves_frozen_work_and_does_not_duplicate(app):
    identifier = await draft(app)
    confirmation = app.button_data("confirm")
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "editMessageText":
            raise TelegramNetworkError(method=method, message="Synthetic result-card failure")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await app.click("confirm")
    assert "уже сохранена" in app.session.calls[-1].text
    await app.click("confirm", data=confirmation)
    await delivery(app).tick()
    assert len(sent(app)) == 1
    assert (await BroadcastResults(app.database).read(identifier)).sent == 1


async def test_rate_limit_retains_attempt_deadline_and_worker_resumes_the_same_job(app):
    identifier = await draft(app)
    await app.click("confirm")
    worker = delivery(app)
    now = datetime.now(UTC)
    worker.clock = lambda: now
    worker.runner.clock = lambda: now
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage" and method.chat_id == 42:
            app.session.calls.append(method)
            raise TelegramRetryAfter(method=method, message="Synthetic delay", retry_after=10)
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await worker.tick()
        await worker.tick()
    assert len(sent(app)) == 1
    assert (await BroadcastResults(app.database).read(identifier)).pending == 1
    now += timedelta(seconds=10)
    await worker.tick()
    assert len(sent(app)) == 2
    assert (await BroadcastResults(app.database).read(identifier)).sent == 1


async def test_two_workers_share_one_recipient_claim(app):
    identifier = await draft(app)
    await app.click("confirm")
    await asyncio.gather(delivery(app).tick(), delivery(app).tick())
    assert len(sent(app)) == 1
    assert (await BroadcastResults(app.database).read(identifier)).sent == 1


async def test_preview_cancelled_before_worker_intake_is_discarded_without_api_calls(app):
    await draft(app)
    identifier = (await app.view()).state.params["form_id"]
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT preview_job FROM broadcast_forms WHERE id=?", (identifier,)
        ) as cursor,
    ):
        job_id = (await cursor.fetchone())[0]
    await app.click("back")
    job = await DeliveryRepository(app.database).get(job_id)
    assert job.scope == PREVIEW
    before = len(sent(app, 1))
    await delivery(app).advance(job_id)
    assert len(sent(app, 1)) == before


async def test_newly_unreachable_known_recipient_is_skipped_before_send(app):
    identifier = await draft(app)
    await app.click("confirm")
    async with app.database.transaction() as connection:
        await record(connection, 42, reachable=False, at=datetime.now(UTC))
    await delivery(app).tick()
    assert not sent(app)
    assert (await BroadcastResults(app.database).read(identifier)).skipped == 1


async def test_abandoning_a_field_edit_restores_existing_body_and_url_buttons(app):
    await draft(app)
    await app.click("buttons")
    await app.text("Website | https://example.test")
    await app.click("buttons")
    await app.click("review")
    assert "URL-кнопок: 1" in app.card_text(focused=True)
    await app.click("body")
    await app.click("review")
    await app.click("confirm")
    await delivery(app).tick()
    assert sent(app)[0].text == "Example bold"
    assert sent(app)[0].reply_markup.inline_keyboard[0][0].url == "https://example.test"


async def test_audience_changes_and_refresh_reuse_content_preview_but_invalidate_old_controls(app):
    await draft(app)
    confirmation = app.button_data("confirm")
    before = [method for method in sent(app, 1) if getattr(method, "text", None) == "Example bold"]
    assert len(before) == 1
    await app.click("audience_all_known")
    await app.click("refresh")
    await app.click("audience_all_known")
    samples = [method for method in sent(app, 1) if getattr(method, "text", None) == "Example bold"]
    assert len(samples) == 1
    await app.click("confirm", data=confirmation)
    assert not await rows(app)
    await app.click("confirm")
    await delivery(app).tick()
    assert len(sent(app)) == 1


async def test_refresh_retains_an_unknown_preview_instead_of_resending_the_same_content(app):
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if (
            method.__api_method__ == "sendMessage"
            and method.chat_id == 1
            and method.text == "Example bold"
        ):
            app.session.calls.append(method)
            raise TelegramNetworkError(method=method, message="Synthetic uncertainty")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport):
        await draft(app)
    before = len(
        [method for method in sent(app, 1) if getattr(method, "text", None) == "Example bold"]
    )
    await app.click("refresh")
    assert (
        len([method for method in sent(app, 1) if getattr(method, "text", None) == "Example bold"])
        == before
    )
    assert "confirm" not in (await app.view()).state.actions
    assert not await rows(app)
