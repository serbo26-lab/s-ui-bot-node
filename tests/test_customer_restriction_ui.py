"""The actual composed profile reuses confirmation, input and contextual return."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from aiogram.types import User

from sui_bot.content.models import utf16_length
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.restrictions.form_store import FEATURE
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.profiles.views import PROFILE
from sui_bot.telegram.restrictions.views import FORM
from sui_bot.telegram.users.params import DIRECTORY
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    result = await create_harness(tmp_path)
    await CustomerRepository(result.database).observe(
        TelegramIdentity(telegram_id=2, username="Invented", first_name="Example"),
        datetime.now(UTC),
    )
    return result


def restrictions(app):
    return Restrictions(app.database, app.settings.is_administrator)


async def profile(app, telegram_id=2):
    await app.text("/admin")
    await app.click("users")
    await app.click("mode_all")
    view = await app.view()
    selected = next(
        name
        for name, value in view.state.actions.items()
        if value.get("telegram_id") == telegram_id
    )
    await app.click(selected)
    assert (await app.view()).state.route == PROFILE


async def preview(app, reason="Repeated misuse"):
    await profile(app)
    await app.click("restriction")
    assert (await app.view()).state.route == FORM
    await app.text(reason)
    assert "save" in (await app.view()).state.actions


async def test_reason_preview_changes_nothing_and_cancel_preserves_exact_source(app):
    await preview(app)
    assert not (await restrictions(app).read(2)).blocked
    assert "Repeated misuse" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == PROFILE
    assert (await app.view()).state.params == {"telegram_id": 2}
    assert await restrictions(app).history(1, 2) == ()
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert (await app.view()).state.params["mode"] == "all"


async def test_confirm_block_return_and_unblock_reuse_same_profile_and_message(app):
    await preview(app)
    message_id = app.session.card_id
    await app.click("save")
    assert app.session.card_id == message_id
    assert (await app.view()).state.route == PROFILE
    assert (await restrictions(app).read(2)).blocked
    assert "Repeated misuse" in app.card_text()
    assert "разблокировать" in " ".join(
        button.text.lower() for row in app.session.markup.inline_keyboard for button in row
    )
    await app.click("restriction")
    assert "save" in (await app.view()).state.actions
    assert "edit" not in (await app.view()).state.actions
    await app.click("save")
    assert (await app.view()).state.route == PROFILE
    assert not (await restrictions(app).read(2)).blocked
    assert len(await restrictions(app).history(1, 2)) == 2


async def test_confirmed_block_stops_incoming_customer_action_with_sql_notice(app):
    await preview(app)
    await app.click("save")
    before = len(app.session.calls)
    await app.text("/start", actor=User(id=2, is_bot=False, first_name="Example"))
    sent = [value for value in app.session.calls[before:] if value.__api_method__ == "sendMessage"]
    assert len(sent) == 1
    assert sent[0].chat_id == 2
    assert "ограничен администратором" in sent[0].text


async def test_reason_edit_and_service_restart_preserve_staged_confirmation(app):
    await preview(app)
    await app.click("edit")
    await app.text("Revised reason")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("save")
    assert (await restrictions(restarted).read(2)).last.reason == "Revised reason"
    assert (await restarted.view()).state.route == PROFILE


async def test_stale_confirm_does_not_override_another_administrator_change(app):
    await preview(app)
    await restrictions(app).change(
        1,
        2,
        True,
        "Other decision",
        expected_revision=0,
        command_id=uuid4().hex,
        now=datetime.now(UTC),
    )
    await app.click("save")
    assert "уже изменён" in app.session.calls[-1].text
    assert (await restrictions(app).read(2)).last.reason == "Other decision"
    assert len(await restrictions(app).history(1, 2)) == 1


async def test_current_administrator_is_protected_in_profile_and_at_final_confirmation(app):
    await profile(app, 1)
    assert "restriction" not in (await app.view()).state.actions
    assert "защищён" in app.card_text()
    await preview(app)
    promoted = app.settings.model_copy(update={"administrators": (1, 2)})
    restarted = Harness(app.bot, app.database, promoted, app.session)
    restarted.updates = app.updates
    await restarted.click("save")
    assert await Restrictions(app.database, promoted.is_administrator).history(1, 2) == ()


@pytest.mark.parametrize("value", [" ", "x" * 2049])
async def test_invalid_reason_does_not_stage_a_block_or_expose_confirmation(app, value):
    await profile(app)
    await app.click("restriction")
    await app.text(value)
    assert "save" not in (await app.view()).state.actions
    assert not (await restrictions(app).read(2)).blocked
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE)
    context = await inputs.current(1, now=datetime.now(UTC))
    assert context.awaiting


async def test_repeated_old_confirmation_cannot_append_another_event(app):
    await preview(app)
    old = app.button_data("save")
    await app.click("save")
    await app.click("save", data=old)
    assert len(await restrictions(app).history(1, 2)) == 1


async def test_supported_unicode_reason_and_long_identity_fit_complete_native_card(app):
    await CustomerRepository(app.database).observe(
        TelegramIdentity(
            telegram_id=2, username="Invented", first_name="🎈" * 256, last_name="🎈" * 256
        ),
        datetime.now(UTC),
    )
    reason = "🎈" * 1024
    await preview(app, reason)
    await app.click("save")
    assert reason in app.card_text()
    assert (await restrictions(app).read(2)).last.reason == reason
    assert utf16_length(app.card_text()) <= 4096
