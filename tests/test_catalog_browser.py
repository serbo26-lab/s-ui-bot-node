"""Catalog metadata is edited through the actual dispatcher, SQL and navigation."""

import json

import pytest
from aiogram.types import MessageEntity, User

from sui_bot.catalog.editing.interaction import FEATURE, CatalogEdits
from sui_bot.catalog.editing.models import EditField
from sui_bot.catalog.editing.store import cancel_context
from sui_bot.catalog.models import OfferMetadata
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.catalog.params import DIRECTORY, FORM, OFFER, SALES
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def directory(app):
    await app.text("/admin")
    await app.click("sales")
    await app.click("catalog")


async def create(app, title="Synthetic offer"):
    await directory(app)
    await app.click("new")
    await app.text(title)
    await app.click("save")
    return (await app.view()).state.params["key"]


async def test_new_offer_is_not_created_until_confirmed_and_stale_save_cannot_duplicate_it(app):
    await directory(app)
    source = await app.view()
    original_message = source.message_id
    await app.click("new")
    assert (await app.view()).state.route == FORM
    assert (await CatalogQueries(app.database).drafts()).total == 0
    await app.text("Synthetic offer")
    preview = await app.view()
    assert (await CatalogQueries(app.database).drafts()).total == 0
    assert "Synthetic offer" in app.card_text()
    assert "ещё не сохранено" in app.card_text()
    assert "Synthetic offer" not in json.dumps(preview.state.model_dump())
    duplicate = app.button_data("save")
    await app.click("save")
    card = await app.view()
    assert card.state.route == OFFER
    assert card.parent_token == source.token
    assert card.message_id == original_message
    assert (await CatalogQueries(app.database).drafts()).total == 1
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE)
    assert await inputs.current(1, now=NOW) is None
    await app.click("save", data=duplicate)
    assert (await CatalogQueries(app.database).drafts()).total == 1
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert app.button_data("offer_0")


async def test_cancelled_new_offer_stays_absent_and_back_restores_the_actual_source(app):
    await directory(app)
    expected = await app.view()
    await app.click("new")
    await app.text("Not saved")
    await app.click("back")
    assert (await app.view()).state.params == expected.state.params
    assert (await CatalogQueries(app.database).drafts()).total == 0
    await app.click("back")
    assert (await app.view()).state.route == SALES
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_title_and_formatted_description_survive_dispatcher_restart_and_explicit_empty(app):
    key = await create(app)
    await app.click("description")
    entities = [MessageEntity(type="bold", offset=0, length=5)]
    await app.text("Hello 👩‍💻", entities=entities)
    staged = await app.view()
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("save")
    value = await CatalogDrafts(app.database).get(key)
    assert value.metadata.description == RichText("Hello 👩‍💻", (Entity("bold", 0, 5),))
    assert (await restarted.view()).state.params["revision"] == 2
    assert (await restarted.view()).parent_token is not None
    await restarted.click("title")
    await restarted.text("Renamed <literal>")
    await restarted.click("save")
    value = await CatalogDrafts(app.database).get(key)
    assert value.metadata.title == "Renamed <literal>"
    assert value.metadata.description.text == "Hello 👩‍💻"
    await restarted.click("description")
    await restarted.click("empty")
    assert "Описание не добавлено" in restarted.card_text()
    await restarted.click("save")
    assert (await CatalogDrafts(app.database).get(key)).metadata.description == RichText("")
    assert staged.state.route == FORM


async def test_menu_exit_cancels_the_form_and_old_controls_cannot_apply_it(app):
    await directory(app)
    await app.click("new")
    await app.text("Cancelled by menu")
    save = app.button_data("save")
    old_message = app.session.card_id
    await app.text("❓ FAQ")
    await app.click("save", data=save, message_id=old_message)
    assert (await CatalogQueries(app.database).drafts()).total == 0


async def test_catalog_page_and_return_position_survive_metadata_changes(app):
    drafts = CatalogDrafts(app.database)
    for index in range(23):
        await drafts.create(
            "offer_" + str(index), OfferMetadata(title="Synthetic " + str(index)), now=NOW
        )
    await directory(app)
    await app.click("next")
    expected = (await app.view()).state.params
    assert expected["page"] == 2
    await app.click("offer_0")
    await app.click("title")
    await app.text("Renamed second-page offer")
    await app.click("save")
    await app.click("back")
    assert (await app.view()).state.params == expected
    assert any(
        "Renamed second-page offer" in button.text
        for row in app.session.markup.inline_keyboard
        for button in row
    )


async def test_conflict_retains_staged_text_and_cancel_restores_current_offer(app):
    key = await create(app)
    await app.click("title")
    await app.text("My staged name")
    drafts = CatalogDrafts(app.database)
    await drafts.edit_metadata(
        key, OfferMetadata(title="Other admin name"), expected_revision=1, now=NOW
    )
    await app.click("save")
    assert (await app.view()).state.route == FORM
    assert "My staged name" in app.card_text()
    assert (await drafts.get(key)).metadata.title == "Other admin name"
    await app.click("back")
    assert (await app.view()).state.route == OFFER
    assert "Other admin name" in app.card_text()


async def test_preview_edit_again_and_invalid_title_never_apply_implicitly(app):
    await directory(app)
    await app.click("new")
    await app.text(" ")
    assert (await CatalogQueries(app.database).drafts()).total == 0
    await app.text("First version")
    await app.click("edit_again")
    await app.text("Final version")
    await app.click("save")
    key = (await app.view()).state.params["key"]
    assert (await CatalogDrafts(app.database).get(key)).metadata.title == "Final version"


async def test_large_stored_description_uses_complete_formatted_pages(app):
    body = RichText("🌐" * 4000, (Entity("bold", 0, 8000),))
    drafts = CatalogDrafts(app.database)
    await drafts.create(
        "large", OfferMetadata(title="Large description", description=body), now=NOW
    )
    await directory(app)
    await app.click("offer_0")
    seen = []
    while True:
        seen.append((await app.view()).state.params["text_page"])
        if "text_next" not in (await app.view()).state.actions:
            break
        await app.click("text_next")
    assert seen == [0, 1, 2]
    assert (await drafts.get("large")).metadata.description == body


async def test_catalog_role_loss_and_wrong_actor_cannot_save(app):
    await directory(app)
    await app.click("new")
    await app.text("Protected")
    data = app.button_data("save")
    outsider = User(id=200, is_bot=False, first_name="Other")
    await app.click("save", data=data, actor=outsider)
    assert (await CatalogQueries(app.database).drafts()).total == 0
    changed = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, changed, app.session)
    denied.updates = app.updates
    await denied.click("save", data=data)
    assert (await CatalogQueries(app.database).drafts()).total == 0


async def test_close_only_removes_the_edit_card_and_keeps_saved_catalog_data(app):
    key = await create(app)
    before = await CatalogDrafts(app.database).get(key)
    await app.click("description")
    await app.text("Not applied")
    await app.click("close")
    assert await CatalogDrafts(app.database).get(key) == before


async def test_lost_presentation_after_save_keeps_one_draft_and_recovers_through_the_catalog(
    app, monkeypatch
):
    await directory(app)
    await app.click("new")
    await app.text("Saved before unknown presentation")
    stale = app.button_data("save")
    source_message = app.session.card_id
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        result = await transport(bot, method, timeout)
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError("Synthetic lost acknowledgement")
        return result

    monkeypatch.setattr(app.session, "make_request", lost)
    with pytest.raises(TimeoutError):
        await app.click("save")
    monkeypatch.setattr(app.session, "make_request", transport)
    assert (await CatalogQueries(app.database).drafts()).total == 1
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await directory(restarted)
    await restarted.click("offer_0")
    assert "Saved before unknown presentation" in restarted.card_text()
    await restarted.click("save", data=stale, message_id=source_message)
    assert (await CatalogQueries(app.database).drafts()).total == 1


async def test_saved_metadata_non_save_button_recovers_receipt_without_ending_newer_input(app):
    await directory(app)
    await app.click("new")
    await app.text("Saved result")
    preview = await app.view()
    form_id, revision = preview.state.params["form_id"], preview.state.params["revision"]
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    edits = CatalogEdits(inputs)
    app.updates += 1
    key = await edits.save(form_id, 1, revision, app.updates, now=NOW)
    app.updates += 1
    await edits.begin(preview, EditField.NEW, app.updates, now=NOW)
    newer = await inputs.current(1, now=NOW)
    await app.click("edit_again")
    assert (await inputs.current(1, now=NOW)).id == newer.id
    assert (await app.view()).state.params["key"] == key
    late = RichText("An earlier answer")
    with pytest.raises(InputUnavailable):
        await edits.capture(newer, late, app.updates - 1, now=NOW)
    assert (await CatalogQueries(app.database).drafts()).total == 1
