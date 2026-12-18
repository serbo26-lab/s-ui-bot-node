"""Composed Telegram flows use real SQL link receipts and contextual list return."""

from datetime import UTC, datetime

import pytest

from sui_bot.faq.editing.interaction import FEATURE as FAQ_INPUT
from sui_bot.information.models import LinkValue, Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.information.link_params import DETAIL, DIRECTORY, FORM
from sui_bot.telegram.information.params import ADMIN
from sui_bot.telegram.screens import ScreenPublisher
from tests.support.telegram_app import Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


def repository(app):
    return InformationRepository(app.database)


async def open_links(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("information")
    await app.click("links")


async def stage(app, *, label="Document", url="https://documents.example.test/document"):
    await app.click("add")
    assert (await app.view()).state.route == FORM
    await app.text(label)
    assert "Пришлите полный адрес" in app.card_text()
    await app.text(url)
    assert "Действие:" in app.card_text()


async def create(app, **values):
    await stage(app, **values)
    await app.click("save")
    return (await app.view()).state.params["identifier"]


async def test_real_name_and_url_inputs_create_one_confirmed_button_with_source_return(app):
    await open_links(app)
    directory = await app.view()
    await stage(app)
    assert not (await repository(app).get()).links
    callback = app.button_data("save")
    assert len(callback.encode()) <= 64
    assert "documents.example.test" not in callback
    await app.click("save")
    assert (await app.view()).state.route == DETAIL
    assert (await app.view()).parent_token == directory.token
    assert len((await repository(app).get()).links) == 1
    await app.click("save", data=callback)
    assert len((await repository(app).get()).links) == 1
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    await app.click("back")
    assert (await app.view()).state.route == ADMIN


async def test_invalid_values_retain_the_correct_step_and_do_not_create_a_link(app):
    await open_links(app)
    await app.click("add")
    await app.text(" ")
    assert "Не удалось принять" in app.session.calls[-1].text
    await app.text("Real name")
    await app.text("javascript:alert(1)")
    assert "Не удалось принять" in app.session.calls[-1].text
    assert not (await repository(app).get()).links
    await app.click("review")
    assert "Сначала завершите ввод" in app.session.calls[-1].text
    await app.text("https://documents.example.test/real")
    await app.click("save")
    assert (await repository(app).get()).links[0].value.label == "Real name"


@pytest.mark.parametrize(
    "action,value",
    [("label", "Renamed document"), ("url", "https://documents.example.test/changed")],
)
async def test_single_field_edit_keeps_other_field_and_identity(app, action, value):
    await open_links(app)
    identifier = await create(app)
    original = (await repository(app).get()).links[0]
    await app.click(action)
    await app.text(value)
    assert (await repository(app).get()).links[0] == original
    await app.click("save")
    saved = (await repository(app).get()).links[0]
    assert saved.id == identifier
    assert getattr(saved.value, action) == value
    other = "url" if action == "label" else "label"
    assert getattr(saved.value, other) == getattr(original.value, other)
    assert (await app.view()).state.route == DETAIL


async def test_review_only_visibility_rejects_text_and_public_projection_tracks_it(app):
    await open_links(app)
    await create(app)
    await app.click("visibility")
    assert "Видимость: выключено" in app.card_text()
    await app.text("Must not rename or replace URL")
    assert "Сейчас открыт предпросмотр" in app.session.calls[-1].text
    await app.click("save")
    current = await repository(app).get()
    assert not current.links[0].value.enabled
    assert current.links[0].value.label == "Document"
    visibility = Visibility(enabled=True, feedback_enabled=True)
    await repository(app).configure(visibility, expected_revision=current.revision)
    await app.text("/information")
    assert not any(button.url for row in app.session.markup.inline_keyboard for button in row)


async def test_order_and_removal_are_confirmed_and_return_to_original_list(app):
    await open_links(app)
    first = await create(app, label="First")
    await app.click("back")
    second = await create(app, label="Second")
    await app.click("up")
    assert [item.id for item in (await repository(app).get()).links] == [first, second]
    await app.click("save")
    assert [item.id for item in (await repository(app).get()).links] == [second, first]
    await app.click("down")
    await app.click("save")
    assert [item.id for item in (await repository(app).get()).links] == [first, second]
    await app.click("remove")
    await app.click("back")
    assert len((await repository(app).get()).links) == 2
    await app.click("remove")
    await app.click("save")
    assert (await app.view()).state.route == DIRECTORY
    assert [item.id for item in (await repository(app).get()).links] == [first]


async def test_second_page_input_and_back_survive_reconstruction(app):
    for index in range(9):
        value = LinkValue(label=f"Document {index}", url=f"https://documents.example.test/{index}")
        await repository(app).add(value, expected_revision=index + 1)
    await open_links(app)
    await app.click("next")
    assert (await app.view()).state.params["page"] == 1
    await app.click("link_0")
    await app.click("label")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text("Restart-safe name")
    await restarted.click("save")
    await restarted.click("back")
    assert (await restarted.view()).state.route == DIRECTORY
    assert (await restarted.view()).state.params["page"] == 1
    assert "Restart-safe name" in restarted.session.markup.inline_keyboard[0][0].text


async def test_stale_preview_cannot_overwrite_another_admin_change(app):
    await open_links(app)
    await stage(app)
    value = LinkValue(label="Another", url="https://documents.example.test/another")
    await repository(app).add(value, expected_revision=1)
    await app.click("save")
    assert "уже изменились" in app.session.calls[-1].text
    assert [item.value.label for item in (await repository(app).get()).links] == ["Another"]
    assert (await app.view()).state.route == FORM


async def test_missing_link_does_not_crash_begin_or_refresh_and_back_still_works(app):
    await open_links(app)
    identifier = await create(app)
    await repository(app).remove(identifier, expected_revision=2)
    await app.click("label")
    assert "уже изменились" in app.session.calls[-1].text
    await app.click("refresh")
    assert "уже недоступны" in app.session.calls[-1].text
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY


async def test_save_receipt_recovers_after_card_publication_failure_without_another_link(
    app, monkeypatch
):
    await open_links(app)
    await stage(app)

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic publication failure")

    with monkeypatch.context() as broken:
        broken.setattr(ScreenPublisher, "show", unavailable)
        with pytest.raises(RuntimeError, match="Synthetic publication"):
            await app.click("save")
    assert len((await repository(app).get()).links) == 1
    await app.click("save")
    assert (await app.view()).state.route == DETAIL
    assert len((await repository(app).get()).links) == 1
    assert (await repository(app).get()).revision == 2


async def test_menu_command_cancels_staged_creation_and_preserves_information_settings(app):
    await open_links(app)
    await stage(app)
    old = app.button_data("save")
    old_message = app.session.card_id
    await app.text("/menu")
    await app.click("save", data=old, message_id=old_message)
    current = await repository(app).get()
    assert not current.links
    assert not current.visibility.enabled


@pytest.mark.parametrize("unicode_path", [False, True])
async def test_maximum_complete_url_and_label_fit_native_preview_and_detail(app, unicode_path):
    await open_links(app)
    base = "https://documents.example.test/"
    padding = (2048 - len(base)) // 2 if unicode_path else 2048 - len(base)
    url = base + ("😀" if unicode_path else "x") * padding
    await stage(app, label="😀" * 32, url=url)
    assert url in app.card_text()
    assert len(app.card_text().encode("utf-16-le")) // 2 <= 4096
    await app.click("save")
    assert url in app.card_text()
    assert len(app.card_text().encode("utf-16-le")) // 2 <= 4096


async def test_revoked_administrator_cannot_confirm_link_preview(app):
    await open_links(app)
    await stage(app)
    callback = app.button_data("save")
    settings = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, settings, app.session)
    denied.updates = app.updates
    await denied.click("save", data=callback)
    assert not (await repository(app).get()).links


async def test_saved_replay_on_old_card_preserves_newer_faq_input(app, monkeypatch):
    await open_links(app)
    await stage(app)
    old_callback, old_message = app.button_data("save"), app.session.card_id

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic publication failure")

    with monkeypatch.context() as broken:
        broken.setattr(ScreenPublisher, "show", unavailable)
        with pytest.raises(RuntimeError, match="Synthetic publication"):
            await app.click("save")
    await app.manage()
    await app.click("add_page")
    inputs = InputCoordinator(app.database)
    inputs.register(FAQ_INPUT)
    before = await inputs.current(1, now=datetime.now(UTC))
    assert before is not None
    assert before.feature == FAQ_INPUT
    assert before.awaiting
    await app.click("save", data=old_callback, message_id=old_message)
    after = await inputs.current(1, now=datetime.now(UTC))
    assert after.feature == before.feature
    assert after.reference == before.reference
    assert after.awaiting
    await app.text("New FAQ entry")
    assert not (await inputs.current(1, now=datetime.now(UTC))).awaiting
    assert len((await repository(app).get()).links) == 1
