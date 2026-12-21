"""Welcome editing and commands run through the composed dispatcher and real SQL."""

from unittest.mock import AsyncMock

import pytest
from aiogram.types import MessageEntity, User

from sui_bot.content.editing.interaction import FEATURE, TextEdits
from sui_bot.content.editing.store import cancel_context
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.texts.params import DIRECTORY, FORM, SLOT
from tests.support.telegram_app import NOW, Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def open_welcome(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    await app.click("slot_0")


def edits(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    return TextEdits(inputs)


def alert(app):
    return next(
        call.text
        for call in reversed(app.session.calls)
        if call.__api_method__ == "answerCallbackQuery"
    )


async def test_native_welcome_preview_is_confirmed_once_and_returns_to_real_source(app):
    await open_welcome(app)
    source = await app.view()
    assert source.state.route == SLOT
    original = await ContentRepository(app.database).snapshot("welcome")
    await app.click("edit")
    assert (await app.view()).state.route == FORM
    await app.text(
        "Hello {bot_name}",
        entities=[MessageEntity(type="bold", offset=6, length=10)],
    )
    review = await app.view()
    assert "Hello Example Bot" in app.card_text()
    assert "ещё не сохранено" in app.card_text()
    assert await ContentRepository(app.database).snapshot("welcome") == original
    assert app.session.contents[app.session.card_id].entities
    await app.click("template")
    assert "Hello {bot_name}" in app.card_text()
    await app.click("result")
    assert "Hello Example Bot" in app.card_text()
    duplicate = app.button_data("save")
    await app.click("save")
    value = await ContentRepository(app.database).snapshot("welcome")
    assert value.value == RichText("Hello {bot_name}", (Entity("bold", 6, 10),))
    assert value.revision == original.revision + 1
    assert (await app.view()).state.route == SLOT
    assert (await app.view()).parent_token == source.parent_token
    assert await edits(app).inputs.current(1, now=NOW) is None
    await app.click("save", data=duplicate)
    assert await ContentRepository(app.database).snapshot("welcome") == value
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
    assert review.parent_token == source.token


async def test_start_renders_current_sql_and_menu_only_restores_keyboard(app):
    content = ContentRepository(app.database)
    value = RichText("Hello {bot_name}", (Entity("italic", 0, 16),))
    await content.update("welcome", value, 1)
    await app.text("/start")
    start = app.session.calls[-1]
    assert start.__api_method__ == "sendMessage"
    assert start.text == "Hello Example Bot"
    assert start.entities[0].length == 17
    keyboard = start.reply_markup
    assert keyboard.is_persistent is False
    assert not keyboard.one_time_keyboard
    assert keyboard.input_field_placeholder == "Выберите действие"
    await app.text("/menu")
    menu = app.session.calls[-1]
    assert menu.text == (await content.get("menu.prompt")).text
    assert "Hello" not in menu.text
    assert menu.reply_markup == keyboard
    await app.text("/start")
    assert app.session.calls[-1].text == "Hello Example Bot"
    assert sum(call.__api_method__ == "getMe" for call in app.session.calls) == 1


async def test_prompt_and_preview_survive_dispatcher_reconstruction(app):
    await open_welcome(app)
    await app.click("edit")
    identifier = (await app.view()).state.params["form_id"]
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text("Restart-safe {bot_name}")
    assert (await restarted.view()).state.params["form_id"] == identifier
    restarted_again = Harness(app.bot, app.database, app.settings, app.session)
    restarted_again.updates = restarted.updates
    await restarted_again.click("save")
    assert (await ContentRepository(app.database).get("welcome")).text == "Restart-safe {bot_name}"


async def test_invalid_variables_and_split_formatting_keep_the_prompt(app):
    await open_welcome(app)
    await app.click("edit")
    await app.click("review")
    assert "Сначала пришлите новый текст" in alert(app)
    await app.text("Unsupported {unknown}")
    assert "Не удалось принять текст" in app.card_text()
    assert (await edits(app).inputs.current(1, now=NOW)).awaiting
    await app.text("{bot_name}", entities=[MessageEntity(type="bold", offset=0, length=3)])
    assert "Не удалось принять текст" in app.card_text()
    await app.text("Valid {bot_name}")
    assert "Valid Example Bot" in app.card_text()
    assert not (await edits(app).inputs.current(1, now=NOW)).awaiting


@pytest.mark.parametrize("command", ["/menu", "/start"])
async def test_commands_cancel_pending_input_without_publishing_it(app, command):
    await open_welcome(app)
    original = await ContentRepository(app.database).snapshot("welcome")
    await app.click("edit")
    await app.text("Not published")
    stale, message = app.button_data("save"), app.session.card_id
    await app.text(command)
    assert app.session.calls[-1].reply_markup.is_persistent is False
    assert await edits(app).inputs.current(1, now=NOW) is None
    await app.click("save", data=stale, message_id=message)
    assert await ContentRepository(app.database).snapshot("welcome") == original


async def test_explicit_empty_is_confirmed_and_later_seed_does_not_restore_it(app):
    await open_welcome(app)
    await app.click("edit")
    await app.click("empty")
    assert "Приветствие пустое" in app.card_text()
    assert (await ContentRepository(app.database).get("welcome")).text
    await app.click("save")
    assert (await ContentRepository(app.database).get("welcome")).text == ""
    await ContentRepository(app.database).seed({"welcome": RichText("Later default")})
    await app.text("/start")
    assert (
        app.session.calls[-1].text
        == (await ContentRepository(app.database).get("menu.prompt")).text
    )


async def test_stale_card_and_concurrent_save_conflicts_preserve_other_administrators_text(app):
    await open_welcome(app)
    content = ContentRepository(app.database)
    await content.update("welcome", RichText("Concurrent first edit"), 1)
    await app.click("edit")
    assert "Этот текст изменился" in alert(app)
    assert await edits(app).inputs.current(1, now=NOW) is None
    await app.click("refresh")
    await app.click("edit")
    await app.text("This preview must not overwrite a later edit")
    await content.update("welcome", RichText("Concurrent second edit"), 2)
    await app.click("save")
    assert "Этот текст изменился" in alert(app)
    assert (await content.get("welcome")).text == "Concurrent second edit"
    await app.click("back")
    assert "Concurrent second edit" in app.card_text()


async def test_wrong_actor_or_lost_admin_cannot_publish_welcome(app):
    await open_welcome(app)
    before = await ContentRepository(app.database).snapshot("welcome")
    await app.click("edit")
    await app.text("Protected preview")
    save = app.button_data("save")
    await app.click("save", data=save, actor=User(id=200, first_name="Other", is_bot=False))
    changed = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, changed, app.session)
    denied.updates = app.updates
    await denied.click("save", data=save)
    assert await ContentRepository(app.database).snapshot("welcome") == before


async def test_imported_unresolved_template_is_retained_and_admin_can_repair_it(app):
    content = ContentRepository(app.database)
    retained = RichText("Existing {support}", (Entity("bold", 0, 8),))
    await content.update("welcome", retained, 1)
    await app.text("/start")
    assert app.session.calls[-1].text == (await content.get("menu.prompt")).text
    assert await content.get("welcome") == retained
    await open_welcome(app)
    assert "Исходный текст не изменён" in app.card_text()
    assert "Existing {support}" in app.card_text()
    await app.click("edit")
    await app.text("Repaired {bot_name}")
    await app.click("save")
    await app.text("/start")
    assert app.session.calls[-1].text == "Repaired Example Bot"


async def test_long_formatted_text_uses_bounded_pages_and_retains_original_slot_position(app):
    value = RichText("A formatted line. " * 200, (Entity("italic", 0, 3400),))
    content = ContentRepository(app.database)
    await content.update("welcome", value, 1)
    await open_welcome(app)
    await app.click("text_next")
    source = await app.view()
    assert source.state.params["text_page"] == 1
    await app.click("edit")
    await app.text(value.text, entities=[MessageEntity(type="italic", offset=0, length=3400)])
    assert "Страница 1/2" in app.card_text()
    assert len(app.card_text()) < 4096
    await app.click("text_next")
    assert "Страница 2/2" in app.card_text()
    assert app.session.contents[app.session.card_id].entities
    await app.click("save")
    assert (await app.view()).state.params["text_page"] == 1
    assert (await app.view()).parent_token == source.parent_token
    assert await content.get("welcome") == value


async def test_review_control_recovers_a_persisted_preview_after_lost_presentation(
    app, monkeypatch
):
    await open_welcome(app)
    original = await ContentRepository(app.database).snapshot("welcome")
    await app.click("edit")
    review, message = app.button_data("review"), app.session.card_id
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        result = await transport(bot, method, timeout)
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError("Synthetic lost acknowledgement")
        return result

    monkeypatch.setattr(app.session, "make_request", lost)
    with pytest.raises(TimeoutError):
        await app.text("Durable {bot_name}")
    monkeypatch.setattr(app.session, "make_request", transport)
    assert not (await edits(app).inputs.current(1, now=NOW)).awaiting
    assert await ContentRepository(app.database).snapshot("welcome") == original
    await app.click("review", data=review, message_id=message)
    assert "Durable Example Bot" in app.card_text()
    assert "save" in (await app.view()).state.actions
    await app.click("save")
    assert (await ContentRepository(app.database).get("welcome")).text == "Durable {bot_name}"


async def test_saved_non_save_control_preserves_newer_input_and_records_update_order(app):
    await open_welcome(app)
    await app.click("edit")
    await app.text("Confirmed {bot_name}")
    preview = await app.view()
    forms = edits(app)
    form_id, revision = preview.state.params["form_id"], preview.state.params["revision"]
    app.updates += 1
    await forms.save(form_id, 1, revision, app.updates, now=NOW)
    app.updates += 1
    await forms.begin(preview, "welcome", app.updates, expected_revision=2, now=NOW)
    newer = await forms.inputs.current(1, now=NOW)
    await app.click("template")
    assert (await forms.inputs.current(1, now=NOW)).id == newer.id
    assert (await app.view()).state.route == SLOT
    earlier = RichText("An earlier answer")
    with pytest.raises(InputUnavailable):
        await forms.capture(newer, earlier, app.updates - 1, now=NOW)


async def test_variable_expansion_is_bounded_before_accepting_text(app, monkeypatch):
    await open_welcome(app)
    await app.click("edit")
    identity = User(id=123456789, is_bot=True, first_name="🌐" * 64)
    monkeypatch.setattr(app.bot, "me", AsyncMock(return_value=identity))
    before = await ContentRepository(app.database).snapshot("welcome")
    await app.text("{bot_name}" * 300)
    assert "Не удалось принять текст" in app.card_text()
    assert (await edits(app).inputs.current(1, now=NOW)).awaiting
    assert await ContentRepository(app.database).snapshot("welcome") == before
