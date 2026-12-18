"""Grouped notice editing uses existing content forms, exact previews and return sources."""

from datetime import UTC, datetime

import pytest
from aiogram.types import MessageEntity, User

from sui_bot.content.editing.interaction import FEATURE as TEXT_INPUT
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.repository import ContentRepository
from sui_bot.content.templates import TEMPLATES
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.reminders.templates import TEMPLATES as NOTICES
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.template_views import DIRECTORY
from sui_bot.telegram.texts.params import FORM, SLOT
from tests.support.telegram_app import Harness
from tests.test_reminder_admin_ui import app as app
from tests.test_reminder_admin_ui import job_count, open_reminders


async def templates(app, kind=None):
    message = await open_reminders(app)
    await app.click("templates")
    assert (await app.view()).state.route == DIRECTORY
    if kind is not None:
        await app.click("kind_" + kind)
    return message


async def selected(app, index=0, kind="paid"):
    message = await templates(app, kind)
    await app.click("template_" + str(index))
    assert (await app.view()).state.route == SLOT
    return message


async def test_grouped_directory_exposes_all_eleven_slots_without_global_duplicates(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    global_slots = [
        value["key"] for value in (await app.view()).state.actions.values() if "key" in value
    ]
    assert global_slots == [key for key, slot in TEMPLATES.items() if slot.directory_visible]
    assert not set(global_slots) & set(NOTICES)
    await app.click("reminders")
    await app.click("templates")
    await app.click("kind_paid")
    paid = (await app.view()).state.actions
    assert len(paid) == 5
    await app.click("back")
    await app.click("kind_trial")
    trial = (await app.view()).state.actions
    assert len(trial) == 6
    assert {value["key"] for value in (*paid.values(), *trial.values())} == set(NOTICES)
    assert await job_count(app) == 0
    assert app.panel.writes == []


@pytest.mark.parametrize("index,key", list(enumerate(NOTICES)))
async def test_each_slot_has_exact_result_raw_view_and_type_source_return(app, index, key):
    kind = NOTICES[key].kind.value
    message = await selected(app, index, kind)
    assert (await app.view()).state.params["key"] == key
    assert "Пример подписки" in app.card_text()
    await app.click("template")
    assert "{subscription_name}" in app.card_text()
    await app.click("result")
    assert "{subscription_name}" not in app.card_text()
    assert "Пример подписки" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.params["kind"] == kind
    await app.click("back")
    assert (await app.view()).state.params["kind"] is None
    await app.click("back")
    assert (await app.view()).state.route == HOME
    assert app.session.card_id == message
    assert await job_count(app) == 0


async def test_rich_variable_input_preview_restart_confirm_and_repeat_use_existing_form(app):
    message = await selected(app)
    key = next(iter(NOTICES))
    content = ContentRepository(app.database)
    before = await content.snapshot(key)
    await app.click("edit")
    assert (await app.view()).state.route == FORM
    assert "{remaining}" in app.card_text()
    assert "empty" not in (await app.view()).state.actions
    variable = "{subscription_name}"
    text = "🦉 " + variable + "\nОсталось: {remaining}"
    await app.text(
        text, entities=[MessageEntity(type="bold", offset=3, length=utf16_length(variable))]
    )
    assert "Пример подписки" in app.card_text()
    assert await content.snapshot(key) == before
    old_save = app.button_data("save")
    restarted = Harness(app.bot, app.database, app.settings, app.session, panel=app.panel)
    restarted.updates = app.updates
    await restarted.click("save")
    stored = await content.snapshot(key)
    assert stored.value == RichText(text, (Entity("bold", 3, utf16_length(variable)),))
    assert stored.revision == before.revision + 1
    await restarted.click("save", data=old_save)
    assert await content.snapshot(key) == stored
    assert restarted.session.card_id == message
    await restarted.click("back")
    assert (await restarted.view()).state.route == DIRECTORY
    assert (await restarted.view()).state.params["kind"] == "paid"
    assert await job_count(app) == 0
    assert app.panel.writes == []


@pytest.mark.parametrize("text", ["", " ", "{unsupported}"])
async def test_invalid_notice_uses_its_own_variable_help_and_keeps_stored_copy(app, text):
    await selected(app)
    before = await ContentRepository(app.database).snapshot(next(iter(NOTICES)))
    await app.click("edit")
    await app.text(text)
    assert "{subscription_name}" in app.card_text()
    assert "Текст не принят" in app.card_text()
    assert await ContentRepository(app.database).snapshot(before.key) == before
    await app.click("back")
    assert (await app.view()).state.route == SLOT


async def test_cancelled_notice_does_not_save_or_create_a_delivery(app):
    await selected(app, 10, "trial")
    key = list(NOTICES)[10]
    before = await ContentRepository(app.database).snapshot(key)
    await app.click("edit")
    await app.text("Edited informational notice {subscription_name}")
    await app.click("back")
    assert await ContentRepository(app.database).snapshot(key) == before
    assert (await app.view()).state.params["key"] == key
    assert await job_count(app) == 0


async def test_unavailable_preview_is_explicit_and_recovers_without_replacing_sql_copy(app):
    await selected(app)
    key = next(iter(NOTICES))
    before = await ContentRepository(app.database).snapshot(key)
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET enabled_json='[1,1,1,1]'")
    await app.click("refresh")
    assert "данные для предпросмотра временно недоступны" in app.card_text()
    assert "{subscription_name}" in app.card_text()
    assert await ContentRepository(app.database).snapshot(key) == before
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE reminder_settings SET enabled_json='[true,true,true,true]'"
        )
    await app.click("result")
    assert "Пример подписки" in app.card_text()
    assert "{subscription_name}" not in app.card_text()


async def test_deleted_or_empty_saved_notice_is_not_recreated_by_seeding_or_browsing(app):
    await templates(app, "paid")
    content = ContentRepository(app.database)
    first, second = list(NOTICES)[:2]
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE content SET deleted=1 WHERE key=?", (first,))
    await content.update(second, RichText(""), expected_revision=1)
    await content.seed({first: RichText("New default"), second: RichText("New default")})
    await app.click("template_0")
    assert "недоступны" in app.session.calls[-1].text
    await app.click("template_1")
    assert "Сохранённый текст пустой" in app.card_text()
    assert await content.get(second) == RichText("")
    with pytest.raises(KeyError):
        await content.get(first)


async def test_another_actor_cannot_use_an_old_template_edit_action(app):
    await selected(app)
    before = await ContentRepository(app.database).snapshot(next(iter(NOTICES)))
    await app.click("edit", actor=User(id=2, is_bot=False, first_name="Invented"))
    assert await ContentRepository(app.database).snapshot(before.key) == before
    inputs = InputCoordinator(app.database)
    inputs.register(TEXT_INPUT)
    assert await inputs.current(2, now=datetime.now(UTC)) is None


@pytest.mark.parametrize(
    "index,expected",
    [
        (0, "{bot_name}"),
        (1, "{bot_name}"),
        (2, "{bot_name}"),
        (3, "без переменных"),
    ],
)
async def test_existing_slots_keep_their_own_input_help(app, index, expected):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    await app.click("slot_" + str(index))
    await app.click("edit")
    await app.text("{remaining}")
    assert expected in app.card_text()
    assert "{subscription_name}" not in app.card_text()
