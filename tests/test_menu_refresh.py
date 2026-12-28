"""Composed menu delivery retains current policy, text input and known transport results."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import SendMessage

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.editing.interaction import FEATURE, cancel_context
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh
from sui_bot.telegram.menu.worker import MenuRefreshWorker
from sui_bot.telegram.trials.controller import TrialController
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import Harness, create_harness

NOW = datetime.now(UTC)


@pytest.fixture
async def menu(tmp_path, monkeypatch):
    # These cases isolate keyboard policy/delivery with an eligible trial.
    # Actual native eligibility is exercised in test_trial_ui separately.
    monkeypatch.setattr(TrialController, "available", AsyncMock(return_value=True))
    app = await create_harness(tmp_path)
    content, policy = ContentRepository(app.database), FeatureRepository(app.database)
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    clock = SimpleNamespace(now=NOW, allowed=True)

    def allowed(actor):
        return actor == 1 and clock.allowed

    refresh = MenuRefresh(
        app.bot,
        content,
        MenuKeyboard(content, policy, allowed),
        ActorLocks(),
        inputs,
        allowed,
        clock=lambda: clock.now,
    )
    return SimpleNamespace(
        runtime=app,
        refresh=refresh,
        content=content,
        policy=policy,
        clock=clock,
        worker=MenuRefreshWorker(refresh),
    )


async def configure(menu, feature, enabled):
    state = await menu.policy.get()
    return await menu.policy.configure(feature, enabled, expected_revision=state.revision)


def sent(app):
    return [call for call in app.session.calls if call.__api_method__ == "sendMessage"]


def labels(markup):
    return [button.text for row in markup.keyboard for button in row]


async def test_explicit_menu_sends_once_and_normal_activity_does_not_repeat_it(menu):
    await menu.runtime.text("/menu")
    assert len(sent(menu.runtime)) == 1
    assert "Выберите раздел" in sent(menu.runtime)[0].text
    assert sent(menu.runtime)[0].disable_notification is None
    await menu.runtime.text("/admin")
    assert len(sent(menu.runtime)) == 1
    await menu.runtime.text("/menu")
    assert len(sent(menu.runtime)) == 2
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 2


async def test_policy_confirmation_sends_one_current_keyboard_and_no_invoice(menu):
    await menu.runtime.text("/menu")
    await menu.runtime.text("/admin")
    await menu.runtime.click("interface")
    await menu.runtime.click("menu")
    await menu.runtime.click("toggle_0")
    assert len(sent(menu.runtime)) == 1
    await menu.runtime.click("confirm")
    assert len(sent(menu.runtime)) == 2
    refreshed = sent(menu.runtime)[-1]
    assert refreshed.text == "Меню обновлено. Выберите раздел ниже."
    assert refreshed.disable_notification is True
    assert "🎁 Тестовый доступ" not in labels(refreshed.reply_markup)
    assert (await menu.runtime.view()).state.route == "admin.menu"
    await menu.runtime.click("refresh")
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 2


async def test_preview_owns_its_update_and_does_not_add_an_automatic_second_prompt(menu):
    await menu.runtime.text("/admin")
    await menu.runtime.click("interface")
    await menu.runtime.click("menu")
    await menu.runtime.click("preview")
    assert len(sent(menu.runtime)) == 1
    assert "Это только просмотр" in sent(menu.runtime)[0].text
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 1


async def test_start_keeps_native_welcome_and_menu_uses_only_short_prompt(menu):
    welcome = RichText("Hello {bot_name}", (Entity("bold", 0, 16),))
    await menu.content.update("welcome", welcome, 1)
    await menu.runtime.text("/start")
    await menu.runtime.text("/start")
    await menu.runtime.text("/menu")
    messages = sent(menu.runtime)
    assert len(messages) == 3
    assert messages[0].text == "Hello Example Bot"
    assert messages[1].text == messages[0].text
    assert messages[0].entities[0].type == "bold"
    assert messages[2].text == "Выберите раздел в меню ниже."


async def test_same_source_update_after_restart_does_not_repeat_menu(menu):
    await menu.runtime.text("/menu")
    # Reuse the actual previously accepted update, not a guessed callback identity.
    accepted = menu.runtime.updates
    restarted = Harness(
        menu.runtime.bot, menu.runtime.database, menu.runtime.settings, menu.runtime.session
    )
    restarted.updates = accepted - 1
    await restarted.text("/menu")
    assert len(sent(menu.runtime)) == 1


async def test_periodic_refresh_tracks_real_keyboard_changes_without_unrelated_notifications(menu):
    await menu.runtime.text("/menu")
    await configure(menu, Feature.TRIAL, False)
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 2
    assert "🎁 Тестовый доступ" not in labels(sent(menu.runtime)[-1].reply_markup)
    await configure(menu, Feature.RENEW, False)
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 2
    await configure(menu, Feature.TRIAL, True)
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 3
    assert "🎁 Тестовый доступ" in labels(sent(menu.runtime)[-1].reply_markup)


async def test_active_faq_input_delays_automatic_menu_until_input_is_finished(menu):
    await menu.runtime.text("/menu")
    await menu.runtime.manage()
    await menu.runtime.click("add_page")
    await configure(menu, Feature.PROXY, False)
    before = len(sent(menu.runtime))
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == before
    await menu.runtime.text("Example guide")
    assert "Example guide" in menu.runtime.card_text()
    assert "ещё не опубликовано" in menu.runtime.card_text()
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == before
    await menu.runtime.text("/admin")
    assert len(sent(menu.runtime)) == before + 1
    assert "Telegram-прокси" not in " ".join(labels(sent(menu.runtime)[-1].reply_markup))


async def test_role_revocation_during_due_retry_never_calls_telegram(menu):
    await menu.runtime.text("/menu")
    await configure(menu, Feature.FAQ, False)
    job = await menu.refresh.receipts.prepare(
        1,
        await menu.refresh.keyboard.build(1),
        [SendMessage(chat_id=1, text="Updated", reply_markup=await menu.refresh.keyboard.build(1))],
        reason=Reason.PERIODIC,
        now=NOW,
    )
    before = len(menu.runtime.session.calls)
    menu.clock.allowed = False
    await menu.refresh.retry(job.id)
    assert len(menu.runtime.session.calls) == before


async def test_automatic_read_failure_does_not_turn_a_successful_action_into_failure(menu, caplog):
    await menu.runtime.text("/menu")
    broken = AsyncMock(side_effect=RuntimeError("Synthetic private payload must not be logged"))
    menu.refresh.keyboard.build = broken
    assert await menu.refresh.automatic(1, reason=Reason.PERIODIC) is False
    assert "RuntimeError" in caplog.text
    assert "private payload" not in caplog.text


async def test_explicit_reason_cannot_use_an_automatic_prompt(menu):
    with pytest.raises(ValueError, match="own content"):
        await menu.refresh.refresh(1, reason=Reason.EXPLICIT, update_id=1)


async def test_busy_explicit_command_explains_retry_without_replacing_live_delivery(menu):
    await menu.runtime.text("/menu")
    markup = await menu.refresh.keyboard.build(1)
    live = await menu.refresh.receipts.prepare(
        1,
        markup,
        [SendMessage(chat_id=1, text="Pending", reply_markup=markup)],
        reason=Reason.EXPLICIT,
        update_id=10,
        now=NOW,
    )
    await menu.refresh.delivery.claim(live.id, now=NOW)
    result = await menu.refresh.show(
        1, RichText("Menu"), markup, reason=Reason.EXPLICIT, update_id=11
    )
    assert result is None
    assert "повторите /menu" in sent(menu.runtime)[-1].text
    assert sent(menu.runtime)[-1].reply_markup is None
    assert (await menu.refresh.receipts.pending(1)).id == live.id


async def test_worker_starts_only_on_lifecycle_and_shutdown_cancels_the_single_task(menu):
    assert menu.worker.task is None
    menu.worker.cycle = AsyncMock()
    await menu.worker.start()
    await asyncio.sleep(0)
    with pytest.raises(RuntimeError, match="already running"):
        await menu.worker.start()
    await menu.worker.stop()
    assert menu.worker.task is None
    menu.worker.cycle.assert_awaited_once()
    await menu.worker.stop()


async def test_bounded_scan_wraps_through_existing_customers_without_giving_them_test_access(menu):
    customers = CustomerRepository(menu.runtime.database)
    markup = await menu.refresh.keyboard.build(1)
    for actor in range(1, 19):
        await customers.observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Test"), NOW
        )
        await menu.refresh.receipts.prepare(
            actor,
            markup,
            [SendMessage(chat_id=actor, text="Older", reply_markup=markup)],
            reason=Reason.PERIODIC,
            now=NOW,
        )
    await configure(menu, Feature.PROXY, False)
    await menu.worker.cycle()
    assert menu.worker.position == 16
    assert len(sent(menu.runtime)) == 1
    await menu.worker.cycle()
    assert menu.worker.position == 0
    assert len(sent(menu.runtime)) == 1
    assert (await menu.refresh.receipts.pending(2)).phase == "ready"


async def test_network_uncertainty_is_retained_and_not_repeated_by_worker(menu, monkeypatch):
    await menu.runtime.text("/menu")
    await configure(menu, Feature.TRIAL, False)
    original = menu.runtime.session.make_request

    async def fail(bot, method, timeout=None):
        if method.__api_method__ == "sendMessage":
            raise TelegramNetworkError(method=method, message="Synthetic uncertainty")
        return await original(bot, method, timeout)

    monkeypatch.setattr(menu.runtime.session, "make_request", fail)
    await menu.worker.cycle()
    pending = await menu.refresh.receipts.pending(1)
    assert pending.phase == "ambiguous"
    monkeypatch.setattr(menu.runtime.session, "make_request", original)
    await menu.worker.cycle()
    assert len(sent(menu.runtime)) == 1
    await menu.runtime.text("/admin")
    assert len(sent(menu.runtime)) == 2


async def test_due_retry_excludes_obsolete_jobs_and_future_rate_limits_before_batch_limit(menu):
    await menu.runtime.text("/menu")
    await configure(menu, Feature.TRIAL, False)
    markup = await menu.refresh.keyboard.build(1)
    job = await menu.refresh.receipts.prepare(
        1,
        markup,
        [SendMessage(chat_id=1, text="New", reply_markup=markup)],
        reason=Reason.PERIODIC,
        now=NOW,
    )
    claim = await menu.refresh.delivery.claim(job.id, now=NOW)
    await menu.refresh.delivery.finish(
        claim, "ready", "rate_limited", not_before=NOW + timedelta(seconds=20)
    )
    assert await menu.refresh.receipts.due(now=NOW, limit=1) == ()
    assert await menu.refresh.receipts.due(now=NOW + timedelta(seconds=20), limit=1) == (job.id,)
    await configure(menu, Feature.TRIAL, True)
    replacement = await menu.refresh.refresh(1, reason=Reason.EVENT, update_id=20)
    assert replacement.id != job.id
    assert await menu.refresh.receipts.due(now=NOW + timedelta(seconds=20)) == ()


@pytest.mark.parametrize("limit", [False, 0, 129])
async def test_invalid_retry_batch_size_is_rejected(menu, limit):
    with pytest.raises(ValueError, match="retry batch"):
        await menu.refresh.receipts.due(now=NOW, limit=limit)


async def test_restart_and_idle_ticks_do_not_poll_trial_or_walk_customers(menu):
    await menu.runtime.text("/menu")
    keyboard = menu.refresh.keyboard
    keyboard.trial_available = AsyncMock(return_value=False)
    receipts = menu.refresh.receipts
    receipts.recipients = AsyncMock(wraps=receipts.recipients)
    for _ in range(4):
        await menu.worker.cycle()
    keyboard.trial_available.assert_not_awaited()
    receipts.recipients.assert_awaited_once()
    assert len(sent(menu.runtime)) == 1
    assert await menu.refresh.automatic(1, reason=Reason.EVENT, update_id=menu.runtime.updates + 1)
    assert "🎁 Тестовый доступ" not in labels(sent(menu.runtime)[-1].reply_markup)
    assert len(sent(menu.runtime)) == 2


async def test_caption_change_refreshes_once_and_idle_worker_still_retries(menu):
    await menu.runtime.text("/menu")
    await menu.worker.cycle()
    await menu.content.update("menu.profile", RichText("Account"), 1)
    await menu.worker.cycle()
    assert "Account" in labels(sent(menu.runtime)[-1].reply_markup)
    markup = await menu.refresh.keyboard.build(1)
    job = await menu.refresh.receipts.prepare(
        1,
        markup,
        [SendMessage(chat_id=1, text="Retry", reply_markup=markup)],
        reason=Reason.EXPLICIT,
        update_id=50,
        now=NOW,
    )
    await menu.worker.cycle()
    await menu.worker.cycle()
    assert (await menu.refresh.delivery.get(job.id)).phase == "done"
    assert sent(menu.runtime)[-1].text == "Retry"
    assert len(sent(menu.runtime)) == 3


async def test_imported_customer_without_menu_does_not_receive_a_background_message(menu):
    await CustomerRepository(menu.runtime.database).observe(
        TelegramIdentity(telegram_id=1, username=None, first_name="Test"), NOW
    )
    await menu.worker.cycle()
    await configure(menu, Feature.PROXY, False)
    await menu.worker.cycle()
    assert not sent(menu.runtime)
