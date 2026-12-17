"""Actual dispatcher integration: current queues, read errors, restart and exact return."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from aiogram.types import User

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.reminders.models import Kind, QueueItem, Stage, Target
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.reminders.params import HOME, QUEUE
from sui_bot.telegram.reminders.views import ReminderViews
from sui_bot.telegram.texts.params import DIRECTORY
from tests.native_panel_fixtures import detail
from tests.support.telegram_app import Harness, create_harness
from tests.trial_fixtures import Panel, offer


@pytest.fixture
async def app(tmp_path):
    panel = Panel()
    expiry = int(datetime.now(UTC).timestamp()) + 600
    panel.cards = [
        detail(
            id=index,
            name=f"Example reminder {index:02}",
            desc="TGID=101 PLAN=example",
            expiry=expiry,
            enable=False,
        )
        for index in range(1, 17)
    ]
    application = await create_harness(tmp_path, panel=panel)
    await offer(application.database, "example")
    application.panel = panel
    try:
        yield application
    finally:
        await application.bot.session.close()


async def open_reminders(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    message = app.session.card_id
    await app.click("reminders")
    assert (await app.view()).state.route == HOME
    assert app.session.card_id == message
    return message


async def job_count(app):
    async with (
        app.database.connect() as connection,
        connection.execute(
            "SELECT COUNT(*) FROM telegram_delivery_jobs WHERE scope='expiry_reminder'"
        ) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_current_eight_row_pages_and_back_restore_exact_text_source(app):
    message = await open_reminders(app)
    assert "Платные подписки: 16" in app.card_text()
    await app.click("queue_paid")
    assert (await app.view()).state.route == QUEUE
    assert "Example reminder 01" in app.card_text()
    assert "Example reminder 08" in app.card_text()
    assert "Example reminder 09" not in app.card_text()
    await app.click("next")
    assert "Example reminder 09" in app.card_text()
    assert "Example reminder 16" in app.card_text()
    assert "Example reminder 01" not in app.card_text()
    await app.click("previous")
    assert "Example reminder 01" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == HOME
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert app.session.card_id == message
    assert await job_count(app) == 0
    assert app.panel.writes == []


async def test_native_error_is_explicit_and_refresh_recovers_without_sending(app):
    app.panel.failure = PanelError("transport_error")
    message = await open_reminders(app)
    assert "Не удалось прочитать" in app.card_text()
    assert "Платные подписки: 0" not in app.card_text()
    await app.click("queue_trial")
    assert "Не удалось прочитать" in app.card_text()
    app.panel.failure = None
    await app.click("refresh")
    assert "Сейчас подходящих" in app.card_text()
    assert app.session.card_id == message
    assert await job_count(app) == 0


async def test_refresh_after_restart_reloads_current_queue_and_clamps_page(app):
    await open_reminders(app)
    await app.click("queue_paid")
    await app.click("next")
    message = app.session.card_id
    old_refresh = app.button_data("refresh")
    restarted = Harness(app.bot, app.database, app.settings, app.session, panel=app.panel)
    restarted.updates = app.updates
    app.panel.cards = app.panel.cards[:3]
    await restarted.click("refresh", data=old_refresh, message_id=message)
    assert "страница 1 из 1" in restarted.card_text()
    assert "Example reminder 03" in restarted.card_text()
    assert "Example reminder 09" not in restarted.card_text()
    assert restarted.session.card_id == message
    assert await job_count(app) == 0


async def test_current_sql_switches_and_edited_copy_are_used_without_reseeding(app):
    await open_reminders(app)
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET paid_enabled=0,revision=revision+1")
    content = ContentRepository(app.database)
    await content.update("reminders.summary", RichText("Edited queue: {paid}"), expected_revision=1)
    await app.click("refresh")
    assert "Edited queue: 0" in app.card_text()
    await app.click("queue_paid")
    assert "Сейчас подходящих" in app.card_text()
    assert await job_count(app) == 0


async def test_old_owner_bound_admin_callback_cannot_be_used_by_another_actor(app):
    await open_reminders(app)
    text = app.card_text()
    before = len(app.session.calls)
    await app.click("queue_paid", actor=User(id=2, is_bot=False, first_name="Other actor"))
    assert app.card_text() == text
    assert not any(
        call.__api_method__.startswith("editMessage") for call in app.session.calls[before:]
    )
    assert await job_count(app) == 0


async def test_long_full_name_uses_shared_text_pages_instead_of_truncation(app):
    long_name = "🦉 " * 1500
    app.panel.cards = [
        detail(
            name=long_name,
            desc="TGID=101 PLAN=example",
            expiry=int(datetime.now(UTC).timestamp()) + 600,
        )
    ]
    await open_reminders(app)
    await app.click("queue_paid")
    message = app.session.card_id
    title = (await ContentRepository(app.database).get("reminders.title")).text

    def body_text():
        value = app.card_text()
        # Native rich headings and ordinary text documents have distinct
        # separators; remove the heading without modifying any body character.
        if value.startswith(title + "\n\n"):
            return value[len(title) + 2 :]
        assert value.startswith(title + "\n")
        return value[len(title) + 1 :]

    texts = [body_text()]
    while any(
        button.callback_data and button.callback_data.endswith(":text_next")
        for row in app.session.markup.inline_keyboard
        for button in row
    ):
        await app.click("text_next")
        texts.append(body_text())
    assert long_name in "".join(texts)
    assert len(texts) > 1
    assert app.session.card_id == message
    assert await job_count(app) == 0


async def test_item_uses_shared_native_user_link_and_informational_expiry_copy(app):
    views = ReminderViews(
        SqlCopy(ContentRepository(app.database)), ReminderSettings(app.database), None
    )
    value = await views.item(
        QueueItem(
            Target("example", 10, 101, Kind.TRIAL, "Example", "Example", 1),
            Stage.EXPIRED,
            informational=True,
        )
    )
    assert any(entity.attributes.get("url") == "tg://user?id=101" for entity in value.entities)
    assert "только информационное уведомление" in value.text


async def test_missing_panel_and_changed_policy_do_not_fabricate_queue_counts(app):
    await open_reminders(app)
    read = app.panel.clients

    async def changing():
        async with app.database.transaction() as connection:
            await connection.execute("UPDATE reminder_settings SET revision=revision+1")
        return await read()

    app.panel.clients = AsyncMock(side_effect=changing)
    await app.click("refresh")
    assert "Не удалось прочитать" in app.card_text()
    absent = Harness(app.bot, app.database, app.settings, app.session, panel=None)
    absent.updates = app.updates
    native_calls = app.panel.clients.await_count
    await absent.click("refresh")
    assert "Не удалось прочитать" in absent.card_text()
    assert app.panel.clients.await_count == native_calls
    assert await job_count(app) == 0
