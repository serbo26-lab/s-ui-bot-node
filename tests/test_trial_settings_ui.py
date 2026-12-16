"""The real dispatcher connects trial settings to existing sales and text flows."""

from copy import deepcopy
from datetime import UTC, datetime

import pytest
from aiogram.types import MessageEntity, User

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.texts.params import SLOT
from sui_bot.telegram.trials.settings_views import FORM, SETTINGS
from sui_bot.trials.settings_editing import TrialSettingsEdits
from sui_bot.trials.settings_store import FEATURE, cancel_context
from tests.support.telegram_app import Harness, create_harness
from tests.trial_fixtures import Panel, offer


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


def editor(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    return TrialSettingsEdits(inputs, app.settings.is_administrator)


async def settings(app):
    await app.text("/admin")
    await app.click("sales")
    await app.click("trial")
    assert (await app.view()).state.route == SETTINGS


async def test_duration_input_preview_cancel_and_exact_sales_return(app):
    await settings(app)
    message = app.session.card_id
    await app.click("duration_days")
    assert (await app.view()).state.route == FORM
    await app.text("14")
    assert (await editor(app).current()).settings.duration_days == 10
    assert "14 дн." in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS
    assert app.session.card_id == message
    await app.click("back")
    assert (await app.view()).state.route == SALES


async def test_confirm_after_restart_and_repeated_callback_change_once(app):
    await settings(app)
    await app.click("duration_days")
    await app.text("14")
    old = app.button_data("save")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("save")
    assert (await restarted.view()).state.route == SETTINGS
    assert (await editor(app).current()).settings.duration_days == 14
    await restarted.click("save", data=old)
    assert (await editor(app).current()).settings.revision == 2


async def test_global_and_repeat_toggles_require_confirmation_and_share_menu_flag(app):
    await settings(app)
    before = await FeatureRepository(app.database).get()
    await app.click("enabled")
    assert (await FeatureRepository(app.database).get()) == before
    await app.click("save")
    after = await FeatureRepository(app.database).get()
    assert after.enabled(Feature.TRIAL) != before.enabled(Feature.TRIAL)
    await app.click("repeat_enabled")
    assert not (await editor(app).current()).settings.repeat_enabled
    await app.click("save")
    assert (await editor(app).current()).settings.repeat_enabled


async def test_description_uses_shared_form_preserves_entities_and_returns_to_settings(app):
    await settings(app)
    await app.click("description")
    assert (await app.view()).state.route == SLOT
    assert (await app.view()).state.params["key"] == "trial.description"
    await app.click("edit")
    await app.text("Try this", entities=[MessageEntity(type="bold", offset=0, length=3)])
    await app.click("save")
    stored = await ContentRepository(app.database).get("trial.description")
    assert stored == RichText("Try this", (Entity("bold", 0, 3),))
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS


async def test_wrong_role_cannot_use_an_old_settings_action(app):
    await settings(app)
    ordinary = User(id=2, is_bot=False, first_name="Invented")
    await app.click("duration_days", actor=ordinary)
    assert await InputCoordinator(app.database).current(2, now=datetime.now(UTC)) is None
    assert (await editor(app).current()).settings.revision == 1


async def test_readonly_inheritance_preview_paginate_and_back_without_native_creation(tmp_path):
    panel = Panel()
    app = await create_harness(tmp_path, panel=panel)
    await offer(app.database, "example")
    content = ContentRepository(app.database)
    original = await content.snapshot("trial.description")
    value = RichText("Preview " * 1000)
    await content.update("trial.description", value, expected_revision=original.revision)
    await settings(app)
    message = app.session.card_id
    await app.click("preview")
    assert (await app.view()).state.route == "admin.trial.preview"
    assert "issue" not in (await app.view()).state.actions
    assert utf16_length(app.card_text()) < 4096
    await app.click("text_next")
    assert app.session.card_id == message
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS
    assert panel.writes == []
    assert panel.cards == []


async def test_native_preview_failure_retains_settings_without_invented_conditions(tmp_path):
    panel = Panel()
    app = await create_harness(tmp_path, panel=panel)
    await offer(app.database, "example")
    panel.failure = PanelError("unavailable")
    await settings(app)
    await app.click("preview")
    assert "Не удалось подтвердить" in app.card_text()
    assert panel.writes == []
    panel.failure = None
    await app.click("refresh")
    assert "Synthetic example" in app.card_text()
    assert "Сброс трафика" in app.card_text()
    assert "Synthetic group" in app.card_text()
    assert "issue" not in (await app.view()).state.actions


async def test_no_basis_preview_is_explicit_and_never_issues(app):
    await settings(app)
    await app.click("preview")
    assert "Не удалось подтвердить" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == SETTINGS


async def test_lost_administrator_role_cannot_confirm_as_allowed_test_participant(app):
    await settings(app)
    await app.click("enabled")
    before = await FeatureRepository(app.database).get()
    policy = app.settings.model_copy(update={"administrators": (3,), "test_users": (1,)})
    restarted = Harness(app.bot, app.database, policy, app.session)
    restarted.updates = app.updates
    await restarted.click("save")
    assert await FeatureRepository(app.database).get() == before


async def test_duration_and_global_switch_preserve_already_issued_native_access(tmp_path):
    panel = Panel()
    app = await create_harness(tmp_path, panel=panel)
    await offer(app.database, "example")
    await app.text("/trial")
    await app.click("issue")
    previous = deepcopy(panel.cards)
    await settings(app)
    await app.click("duration_days")
    await app.text("14")
    await app.click("save")
    await app.click("enabled")
    await app.click("save")
    assert panel.cards == previous
    assert len(panel.writes) == 1


async def test_customer_long_description_uses_pages_and_old_issue_still_checks_current_flag(
    tmp_path,
):
    panel = Panel()
    app = await create_harness(tmp_path, panel=panel)
    await offer(app.database, "example")
    content = ContentRepository(app.database)
    original = await content.snapshot("trial.description")
    await content.update(
        "trial.description", RichText("🎈" * 4000), expected_revision=original.revision
    )
    await app.text("/trial")
    assert utf16_length(app.card_text()) < 4096
    message = app.session.card_id
    await app.click("text_next")
    assert app.session.card_id == message
    assert (await app.view()).state.params["text_page"] == 1
    assert panel.writes == []
    issue = app.button_data("issue")
    menu = FeatureRepository(app.database)
    current = await menu.get()
    await menu.configure(Feature.TRIAL, False, expected_revision=current.revision)
    await app.click("issue", data=issue)
    assert panel.writes == []
    assert "Сейчас тест недоступен" in app.card_text()


async def test_saved_duration_is_used_by_the_next_new_native_grant(tmp_path):
    panel = Panel()
    app = await create_harness(tmp_path, panel=panel)
    await offer(app.database, "example")
    await settings(app)
    await app.click("duration_days")
    await app.text("14")
    await app.click("save")
    await app.text("/trial")
    assert "Срок теста: 14" in app.card_text()
    before = int(datetime.now(UTC).timestamp())
    await app.click("issue")
    after = int(datetime.now(UTC).timestamp())
    assert len(panel.writes) == 1
    assert before + 14 * 86400 <= panel.cards[0]["expiry"] <= after + 14 * 86400
