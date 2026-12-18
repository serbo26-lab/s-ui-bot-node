"""Information uses SQL routes, current flags and the existing native text editor."""

import pytest
from aiogram.types import MessageEntity, User

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.information.contacts import PublicContacts
from sui_bot.information.models import LinkValue, Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.telegram.information.params import ADMIN, CONFIRM, FEEDBACK, PUBLIC
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.texts.params import SLOT
from tests.support.telegram_app import Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


def repository(app):
    return InformationRepository(app.database)


async def enable(app, *, feedback=True):
    current = await repository(app).get()
    value = Visibility(enabled=True, feedback_enabled=feedback)
    await repository(app).configure(value, expected_revision=current.revision)


def labels(app):
    return [button.text for row in app.session.calls[-1].reply_markup.keyboard for button in row]


def urls(app):
    return [
        button.url for row in app.session.markup.inline_keyboard for button in row if button.url
    ]


async def open_settings(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("information")


async def test_hidden_by_default_with_explicit_unavailable_entry_and_no_contacts(app):
    await app.text("/menu")
    assert "ℹ️ Информация" not in labels(app)
    await app.text("/information")
    assert (await app.view()).state.route == PUBLIC
    assert "сейчас недоступен" in app.card_text()
    assert not urls(app)


async def test_confirmation_does_not_mutate_before_save_or_toggle_back_on_duplicate(app):
    await open_settings(app)
    origin = await app.view()
    await app.click("menu")
    assert (await app.view()).state.route == CONFIRM
    assert not (await repository(app).get()).visibility.enabled
    await app.click("back")
    assert not (await repository(app).get()).visibility.enabled
    await app.click("menu")
    duplicate = app.button_data("confirm")
    await app.click("confirm")
    assert (await app.view()).state.route == ADMIN
    assert (await app.view()).parent_token == origin.parent_token
    before = await repository(app).get()
    assert before.visibility.enabled
    await app.click("confirm", data=duplicate)
    assert await repository(app).get() == before
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
    await app.text("/menu")
    assert "ℹ️ Информация" in labels(app)


async def test_stale_preview_cannot_overwrite_another_admin(app):
    await open_settings(app)
    await app.click("menu")
    value = Visibility(enabled=False, feedback_enabled=False)
    await repository(app).configure(value, expected_revision=1)
    await app.click("confirm")
    assert (await repository(app).get()).visibility == value
    assert "уже изменились" in app.session.calls[-1].text


async def test_confirmation_and_context_survive_dispatcher_reconstruction(app):
    await open_settings(app)
    await app.click("menu")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("confirm")
    assert (await repository(app).get()).visibility.enabled
    await restarted.click("back")
    assert (await restarted.view()).state.route == "admin.home"


async def test_feedback_has_independent_visibility_and_no_invented_contact(app):
    await enable(app)
    await app.text("/information")
    await app.click("feedback")
    assert (await app.view()).state.route == FEEDBACK
    assert "Публичные контакты пока не указаны" in app.card_text()
    assert not urls(app)
    await app.click("back")
    assert (await app.view()).state.route == PUBLIC
    value = Visibility(enabled=True, feedback_enabled=False)
    await repository(app).configure(value, expected_revision=2)
    await app.click("refresh")
    assert "feedback" not in (await app.view()).state.actions
    assert (await repository(app).get()).visibility.enabled


@pytest.mark.parametrize("disable_menu", [True, False])
async def test_old_feedback_controls_withdraw_contacts_when_current_flags_deny_them(
    app, disable_menu
):
    contacts = PublicContacts(telegram_username="example_contact", email="public@example.test")
    configured = Harness(app.bot, app.database, app.settings, app.session, public_contacts=contacts)
    await enable(configured)
    await configured.text("/information")
    await configured.click("feedback")
    assert "public@example.test" in configured.card_text()
    value = configured.session.contents[configured.session.card_id]
    assert {entity.type for entity in value.entities} >= {"email", "text_link"}
    visibility = Visibility(enabled=not disable_menu, feedback_enabled=False)
    await repository(app).configure(visibility, expected_revision=2)
    await configured.click("refresh")
    assert "public@example.test" not in configured.card_text()
    assert "example_contact" not in configured.card_text()
    assert "сейчас недоступен" in configured.card_text()
    assert not urls(configured)


async def test_public_links_and_body_paginate_without_losing_feedback_return(app):
    current = repository(app)
    for index in range(10):
        value = LinkValue(label=f"Document {index}", url=f"https://documents.example.test/{index}")
        await current.add(value, expected_revision=index + 1)
    body = RichText("Native information. " * 180, (Entity("italic", 0, 3600),))
    await ContentRepository(app.database).update("information.body", body, 1)
    await enable(app)
    await app.text("ℹ️ Информация")
    assert len(urls(app)) == 8
    await app.click("links_next")
    await app.click("text_next")
    source = await app.view()
    assert source.state.params == {"text_page": 1, "links_page": 1}
    assert len(urls(app)) == 2
    assert len(app.card_text()) < 4096
    await app.click("feedback")
    await app.click("back")
    assert (await app.view()).state.params == source.state.params
    value = Visibility(enabled=False, feedback_enabled=True)
    await current.configure(value, expected_revision=12)
    await app.click("refresh")
    assert not urls(app)
    assert "Native information" not in app.card_text()


@pytest.mark.parametrize(
    "action,key", [("body", "information.body"), ("feedback_body", "information.feedback.body")]
)
async def test_shared_text_editor_retains_native_text_and_returns_to_real_source(app, action, key):
    await open_settings(app)
    await app.click(action)
    assert (await app.view()).state.route == SLOT
    assert "Приветствие появляется" not in app.card_text()
    assert "соответствующей странице раздела" in app.card_text()
    source = await app.view()
    await app.click("edit")
    assert "новое приветствие" not in app.card_text().lower()
    await app.text("About {bot_name}", entities=[MessageEntity(type="bold", offset=0, length=16)])
    assert "About Example Bot" in app.card_text()
    assert (await ContentRepository(app.database).get(key)).text == ""
    assert "Сохранить текст" in [
        button.text for row in app.session.markup.inline_keyboard for button in row
    ]
    await app.click("save")
    assert (await ContentRepository(app.database).get(key)).text == "About {bot_name}"
    assert (await app.view()).parent_token == source.parent_token
    await app.click("back")
    assert (await app.view()).state.route == ADMIN
    assert not (await repository(app).get()).visibility.enabled


async def test_new_slots_are_also_reachable_from_shared_text_directory(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    await app.click("slot_1")
    assert (await app.view()).state.params["key"] == "information.body"
    await app.click("edit")
    await app.click("empty")
    assert "Описание пустое" in app.card_text()
    await app.click("save")
    assert (await ContentRepository(app.database).get("information.body")).text == ""


async def test_changed_administrator_cannot_confirm_earlier_settings(app):
    await open_settings(app)
    await app.click("menu")
    data = app.button_data("confirm")
    settings = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, settings, app.session)
    denied.updates = app.updates
    await denied.click("confirm", data=data)
    assert not (await repository(app).get()).visibility.enabled


async def test_other_actor_cannot_use_an_admin_confirmation(app):
    await open_settings(app)
    await app.click("menu")
    await app.click("confirm", actor=User(id=2, is_bot=False, first_name="Other"))
    assert not (await repository(app).get()).visibility.enabled


async def test_committed_visibility_survives_publication_failure_and_reopen(app, monkeypatch):
    await open_settings(app)
    await app.click("menu")

    async def unavailable_screen(*args, **kwargs):
        raise RuntimeError("Synthetic Telegram publication failure")

    with monkeypatch.context() as stopped:
        stopped.setattr(ScreenPublisher, "show", unavailable_screen)
        with pytest.raises(RuntimeError, match="Synthetic Telegram"):
            await app.click("confirm")
    assert (await repository(app).get()).visibility.enabled
    await open_settings(app)
    assert "Раздел в меню: включено" in app.card_text()
    assert (await repository(app).get()).revision == 2


async def test_missing_published_body_is_retained_and_explicitly_unavailable(app):
    content = ContentRepository(app.database)
    await content.delete("information.body", 1)
    await enable(app)
    await app.text("/information")
    assert "сейчас недоступен" in app.card_text()
    assert not urls(app)
    await content.seed({"information.body": RichText("Must not reappear")})
    with pytest.raises(KeyError):
        await content.get("information.body")


async def test_menu_entry_ends_pending_editor_without_publishing_it(app):
    await enable(app)
    await open_settings(app)
    await app.click("body")
    await app.click("edit")
    await app.text("Not saved")
    await app.text("ℹ️ Информация")
    assert (await app.view()).state.route == PUBLIC
    assert (await ContentRepository(app.database).get("information.body")).text == ""
    await app.click("close")
    assert app.session.calls[-1].__api_method__ == "answerCallbackQuery"


@pytest.mark.parametrize(
    "contact",
    [
        PublicContacts(telegram_username="example_contact"),
        PublicContacts(email="public@example.test"),
    ],
)
async def test_one_explicit_contact_does_not_invent_the_other(app, contact):
    configured = Harness(app.bot, app.database, app.settings, app.session, public_contacts=contact)
    await enable(configured)
    await configured.text("/information")
    await configured.click("feedback")
    assert ("Telegram:" in configured.card_text()) == (contact.telegram_username is not None)
    assert ("Электронная почта:" in configured.card_text()) == (contact.email is not None)


async def test_fixed_document_slots_validate_replace_and_clear_independently(app):
    await open_settings(app)
    await app.click("menu")
    await app.click("confirm")
    for key in ("privacy", "agreement"):
        await app.click(key)
        await app.click("edit")
        await app.text("https://user:pass@example.test/rejected")
        assert "save" not in (await app.view()).state.actions
        await app.text("https://example.test/" + key)
        assert not (await ContentRepository(app.database).get("information." + key + ".url")).text
        await app.click("save")
        await app.click("back")
    await app.text("/information")
    assert urls(app) == ["https://example.test/privacy", "https://example.test/agreement"]
    await open_settings(app)
    await app.click("privacy")
    await app.click("edit")
    await app.click("empty")
    await app.click("save")
    await app.text("/information")
    assert urls(app) == ["https://example.test/agreement"]
