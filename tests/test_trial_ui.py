"""Real composed first-trial routes, shared subscription card and restart recovery."""

from datetime import UTC, datetime

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.prototype.composition import compose
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS
from sui_bot.telegram.trials.views import TRIAL
from sui_bot.trials import store
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.models import Phase
from tests.native_panel_fixtures import detail
from tests.support.telegram_app import create_harness
from tests.trial_fixtures import Panel, offer


async def test_repeat_preview_and_issue_reuse_shared_card_after_observed_end(tmp_path):
    native = Panel()
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    await app.text("/trial")
    await app.click("issue")
    assert (await app.view()).state.route == SUBSCRIPTIONS
    native.cards = []
    await TrialHistory(app.database, native, "primary").observe(now=datetime.now(UTC))
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE trial_settings SET repeat_enabled=1,cooldown_days=0,revision=revision+1"
        )
    await app.text("/trial")
    assert (await app.view()).state.route == TRIAL
    assert "issue" in (await app.view()).state.actions
    assert len(native.writes) == 1
    await app.click("issue")
    assert (await app.view()).state.route == SUBSCRIPTIONS
    assert len(native.writes) == 2
    await app.click("refresh")
    assert len(native.writes) == 2
    await app.bot.session.close()


async def test_no_panel_shows_unavailable_and_cannot_create_through_old_demo_entry(tmp_path):
    app = await create_harness(tmp_path)
    await app.text("/trial")
    assert (await app.view()).state.route == TRIAL
    assert "Сейчас тест недоступен" in app.card_text()
    assert "issue" not in (await app.view()).state.actions
    await app.bot.session.close()


def latest_keyboard(app):
    return [
        call.reply_markup
        for call in app.session.calls
        if call.__class__.__name__ == "SendMessage"
        and call.reply_markup is not None
        and hasattr(call.reply_markup, "keyboard")
    ][-1].keyboard


async def test_trial_keyboard_visibility_uses_current_native_presence_and_new_history(tmp_path):
    native = Panel()
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    service = TrialIssuance(app.database, native, "primary", lambda owner: owner == 1)
    await app.text("/start")
    assert any(
        button.text == "🎁 Тестовый доступ" for row in latest_keyboard(app) for button in row
    )
    assert await service.available(1)
    await service.issue(1)
    assert not await service.available(1)
    await app.text("/menu")
    assert all(
        button.text != "🎁 Тестовый доступ" for row in latest_keyboard(app) for button in row
    )
    await app.bot.session.close()


async def test_preview_is_readonly_and_confirmation_opens_shared_new_trial_card(tmp_path):
    native = Panel()
    native.ip_observation = ClientIP(True, 3, 0)
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    await app.text("/trial")
    assert (await app.view()).state.route == TRIAL
    assert native.writes == []
    assert "Срок теста: 10" in app.card_text()
    await app.click("issue")
    view = await app.view()
    assert view.state.route == SUBSCRIPTIONS
    assert "Тестовый доступ   🟢 Активна" in app.card_text()
    assert "Лимит IP: 3" in app.card_text()
    assert "Активных IP: 0" in app.card_text()
    assert len(native.writes) == 1
    await app.click("refresh")
    assert len(native.writes) == 1
    await app.text("/subscriptions")
    assert (await app.view()).state.route == SUBSCRIPTIONS
    assert "Тестовый доступ   🟢 Активна" in app.card_text()
    await app.bot.session.close()


async def test_old_native_test_blocks_preview_without_becoming_new_bot_access(tmp_path):
    native = Panel()
    native.cards = [detail(desc="TGID=1 PLAN=trial TEST", enable=False, expiry=1)]
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    await app.text("/trial")
    assert "Сейчас тест недоступен" in app.card_text()
    assert native.writes == []
    await app.text("/subscriptions")
    assert "issue" not in (await app.view()).state.actions
    assert "Тест ·" not in app.card_text()
    await app.bot.session.close()


async def test_pending_attempt_survives_composition_restart_and_reopening_never_creates(tmp_path):
    native = Panel()
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    await app.text("/trial")
    assert "refresh" not in (await app.view()).state.actions
    service = TrialIssuance(app.database, native, "primary", lambda owner: owner == 1)
    saved = await service.prepare(1)
    async with app.database.transaction() as connection:
        assert await store.claim(connection, saved)
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=native)
    await app.text("/trial")
    assert "результат пока не подтверждён" in app.card_text()
    assert "reconcile" in (await app.view()).state.actions
    await app.click("reconcile")
    assert (await service.existing(1)).phase == Phase.RECOVERY
    assert native.writes == []
    await app.text("/trial")
    assert native.writes == []
    await app.bot.session.close()


async def test_withdrawing_trial_after_preview_blocks_old_issue_button(tmp_path):
    native = Panel()
    app = await create_harness(tmp_path, panel=native)
    await offer(app.database, "example")
    await app.text("/trial")
    policies = FeatureRepository(app.database)
    current = await policies.get()
    await policies.configure(Feature.TRIAL, False, expected_revision=current.revision)
    await app.click("issue")
    assert native.writes == []
    assert "Сейчас тест недоступен" in app.card_text()
    await app.bot.session.close()
