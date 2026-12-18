"""Real dispatcher policy edits reuse shared forms and retain their exact source."""

from datetime import UTC, datetime

import pytest
from aiogram.types import User

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.reminders.form_store import FEATURE, cancel_context
from sui_bot.reminders.models import Policy
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.policy_views import FORM, SETTINGS, STAGE, duration
from sui_bot.telegram.texts.params import DIRECTORY
from tests.support.telegram_app import Harness
from tests.test_reminder_admin_ui import app as app
from tests.test_reminder_admin_ui import job_count, open_reminders


async def settings(app):
    message = await open_reminders(app)
    await app.click("settings")
    assert (await app.view()).state.route == SETTINGS
    return message


def registered_inputs(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    return inputs


async def test_explicit_interval_units_cancel_and_exact_stage_settings_texts_return(app):
    message = await settings(app)
    await app.click("stage_3")
    assert (await app.view()).state.route == STAGE
    assert "12 ч." in app.card_text()
    await app.click("hours")
    assert "число часов" in app.card_text()
    await app.text("6")
    assert (await app.view()).state.route == FORM
    assert "Станет: 6 ч." in app.card_text()
    assert (await ReminderSettings(app.database).read()).policy == Policy()
    await app.click("back")
    assert (await app.view()).state.route == STAGE
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS
    await app.click("back")
    assert (await app.view()).state.route == HOME
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert app.session.card_id == message
    assert await job_count(app) == 0
    assert app.panel.writes == []


async def test_interval_save_after_restart_and_repeated_callback_changes_once(app):
    message = await settings(app)
    await app.click("stage_0")
    await app.click("days")
    await app.text("4")
    previous_save = app.button_data("save")
    restarted = Harness(app.bot, app.database, app.settings, app.session, panel=app.panel)
    restarted.updates = app.updates
    await restarted.click("save")
    assert (await restarted.view()).state.route == STAGE
    assert "4 дн." in restarted.card_text()
    assert restarted.session.card_id == message
    before = await ReminderSettings(app.database).read()
    await restarted.click("save", data=previous_save)
    assert await ReminderSettings(app.database).read() == before
    assert before.policy.intervals == (345600, 172800, 86400, 43200)
    assert await job_count(app) == 0
    assert app.panel.writes == []


@pytest.mark.parametrize("action,attribute", [("paid", "paid"), ("trial", "trial")])
async def test_type_switch_is_confirmed_and_current_queue_uses_saved_policy(app, action, attribute):
    await settings(app)
    before = await ReminderSettings(app.database).read()
    await app.click(action)
    assert await ReminderSettings(app.database).read() == before
    await app.click("save")
    assert not getattr((await ReminderSettings(app.database).read()).policy, attribute)
    assert (await app.view()).state.route == SETTINGS
    await app.click("back")
    if action == "paid":
        assert "Платные подписки: 0" in app.card_text()
    assert await job_count(app) == 0


async def test_stage_switch_retains_interval_and_edit_again_requires_new_capture(app):
    await settings(app)
    await app.click("stage_3")
    await app.click("toggle")
    await app.click("save")
    policy = (await ReminderSettings(app.database).read()).policy
    assert not policy.enabled[3]
    assert policy.intervals == Policy().intervals
    await app.click("hours")
    await app.text("6")
    await app.click("edit")
    await app.text("8")
    await app.click("save")
    assert (await ReminderSettings(app.database).read()).policy.intervals[3] == 28800
    assert not (await ReminderSettings(app.database).read()).policy.enabled[3]


async def test_invalid_order_keeps_input_and_old_role_cannot_start_a_form(app):
    await settings(app)
    old_paid = app.button_data("paid")
    await app.click("stage_0")
    await app.click("days")
    await app.text("2")
    assert "разными и идти по убыванию" in app.card_text()
    assert (await registered_inputs(app).current(1, now=datetime.now(UTC))).awaiting
    await app.text("4")
    await app.click("back")
    before = await ReminderSettings(app.database).read()
    await app.click("paid", data=old_paid, actor=User(id=2, is_bot=False, first_name="Invented"))
    assert await ReminderSettings(app.database).read() == before
    assert await registered_inputs(app).current(2, now=datetime.now(UTC)) is None


async def test_other_administrator_change_rejects_old_save_without_overwriting_neighbors(app):
    await settings(app)
    await app.click("paid")
    # Native SQL represents a concurrently confirmed second administrator's
    # policy; the UI callback must reject its stale expected revision.
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET trial_enabled=0,revision=2")
    await app.click("save")
    assert "Ничего не перезаписано" in app.session.calls[-1].text
    latest = await ReminderSettings(app.database).read()
    assert latest.revision == 2
    assert latest.policy.paid
    assert not latest.policy.trial
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS
    assert "Тестовый доступ: выключено" in app.card_text()


@pytest.mark.parametrize("seconds,expected", [(172800, "2 дн."), (21600, "6 ч."), (90, "90 сек.")])
async def test_display_preserves_exact_interval_without_rounding(app, seconds, expected):
    assert await duration(SqlCopy(ContentRepository(app.database)), seconds) == expected


async def test_current_sql_copy_is_used_without_overwriting_an_empty_saved_title(app):
    content = ContentRepository(app.database)
    await content.update("reminders.policy.body", RichText("Edited settings"), expected_revision=1)
    await settings(app)
    assert "Edited settings" in app.card_text()
    assert await job_count(app) == 0


async def test_missing_policy_does_not_create_defaults_or_break_the_overview(app):
    await open_reminders(app)
    async with app.database.transaction() as connection:
        await connection.execute("DELETE FROM reminder_settings")
    await app.click("settings")
    assert "изменение недоступно" in app.session.calls[-1].text
    assert (await app.view()).state.route == HOME
    assert app.panel.writes == []
