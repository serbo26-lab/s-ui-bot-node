"""Group selection exercises the composed dispatcher, real SQL and typed HTTP adapter."""

import json

import httpx
import pytest
from aiogram.types import User

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.catalog.models import OfferMetadata
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.catalog.groups.params import GROUP_FORM, GROUPS
from sui_bot.telegram.catalog.params import OFFER
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.panel_groups import GroupServer
from tests.support.telegram_app import NOW, Harness, create_harness
from tests.test_catalog_browser import create, directory


@pytest.fixture
async def app(tmp_path, native_settings):
    server = GroupServer(count=17)
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        yield await create_harness(tmp_path, panel=panel), server, panel


def offline(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    return GroupBindings(inputs, None, None)


def alert(app):
    return next(
        call.text
        for call in reversed(app.session.calls)
        if call.__api_method__ == "answerCallbackQuery"
    )


async def preview(app):
    key = await create(app)
    await app.click("groups")
    await app.click("group_0")
    return key


async def test_confirmed_group_preserves_public_title_and_original_offer_return(app):
    bot, server, _ = app
    key = await create(bot)
    offer = await bot.view()
    assert server.calls == []
    await bot.click("groups")
    directory = await bot.view()
    assert directory.state.route == GROUPS
    await bot.click("group_0")
    staged = await bot.view()
    assert staged.state.route == GROUP_FORM
    assert "Exact group 00" in bot.card_text()
    assert "Локаций: 0" in bot.card_text()
    assert "без ограничения" in bot.card_text()
    assert await offline(bot).binding(key) is None
    assert (await CatalogDrafts(bot.database).get(key)).revision == 1
    assert "Exact group" not in json.dumps(staged.state.model_dump())
    await bot.text("A free-text group must not be accepted")
    assert "Текст сообщения не меняет группу" in bot.card_text()
    assert (await bot.view()).token == staged.token
    assert not (await offline(bot).inputs.current(1, now=NOW)).awaiting
    duplicate = bot.button_data("save")
    await bot.click("save")
    result = await offline(bot).binding(key)
    assert result.group_name == "Exact group 00"
    assert len(result.group_fingerprint) == 64
    assert (await bot.view()).state.route == OFFER
    assert (await bot.view()).parent_token == offer.parent_token
    draft = await CatalogDrafts(bot.database).get(key)
    assert draft.metadata.title == "Synthetic offer"
    assert draft.revision == 2
    assert await offline(bot).inputs.current(1, now=NOW) is None
    # A saved local receipt remains resolvable even after panel configuration is removed.
    restarted = Harness(bot.bot, bot.database, bot.settings, bot.session)
    restarted.updates = bot.updates
    server.failure = True
    await restarted.click("save", data=duplicate)
    assert await offline(bot).binding(key) == result
    assert (await restarted.view()).state.route == OFFER
    await restarted.click("groups")
    assert "ещё не настроено" in restarted.card_text()
    assert "привязка сохранена" in restarted.card_text()
    assert directory.parent_token == offer.token


async def test_pagination_cancel_and_save_restore_exact_groups_and_offer_sources(app):
    bot, _, _ = app
    key = await create(bot)
    original = await bot.view()
    await bot.click("groups")
    first = await bot.view()
    await bot.click("next")
    second = await bot.view()
    assert second.state.params["page"] == 2
    assert second.state.params["cursor"].endswith(":8")
    assert second.parent_token == first.token
    await bot.click("group_0")
    await bot.click("back")
    assert (await bot.view()).state.params == second.state.params
    assert await offline(bot).binding(key) is None
    await bot.click("back")
    assert (await bot.view()).state.params == first.state.params
    await bot.click("next")
    await bot.click("group_0")
    await bot.click("save")
    assert (await bot.view()).state.route == OFFER
    assert (await bot.view()).parent_token == original.parent_token
    assert (await offline(bot).binding(key)).group_name == "Exact group 08"


async def test_preview_survives_dispatcher_reconstruction_and_saves_same_form(app):
    bot, _, panel = app
    key = await preview(bot)
    form_id = (await bot.view()).state.params["form_id"]
    restarted = Harness(bot.bot, bot.database, bot.settings, bot.session, panel=panel)
    restarted.updates = bot.updates
    await restarted.click("save")
    assert (await offline(bot).get(form_id, 1)).phase == "saved"
    assert (await offline(bot).binding(key)).group_name == "Exact group 00"
    assert (await restarted.view()).state.route == OFFER


@pytest.mark.parametrize(
    "change",
    [
        {"name": "Changed exact name"},
        {"nodes": [1]},
        {"limit": 3},
    ],
)
async def test_changed_facts_retain_review_and_do_not_apply_binding(app, change):
    bot, server, _ = app
    key = await preview(bot)
    staged = await bot.view()
    server.change(0, **change)
    await bot.click("save")
    assert (await bot.view()).token == staged.token
    assert await offline(bot).binding(key) is None
    assert (await CatalogDrafts(bot.database).get(key)).revision == 1
    assert await offline(bot).inputs.current(1, now=NOW) is not None
    assert alert(bot)


async def test_remote_failure_retains_preview_and_confirm_retry_does_not_duplicate(app):
    bot, server, _ = app
    key = await preview(bot)
    server.failure = True
    await bot.click("save")
    assert "Изменения не применены" in alert(bot)
    assert await offline(bot).binding(key) is None
    server.failure = False
    await bot.click("save")
    expected = await offline(bot).binding(key)
    server.failure = True
    await bot.click("groups")
    assert "Не удалось получить группы" in bot.card_text()
    assert "параметры группы сейчас не удалось подтвердить" in bot.card_text()
    assert await offline(bot).binding(key) == expected


async def test_concurrent_catalog_edit_conflicts_without_overwriting_public_metadata(app):
    bot, _, _ = app
    key = await preview(bot)
    drafts = CatalogDrafts(bot.database)
    await drafts.edit_metadata(
        key, OfferMetadata(title="New concurrent title"), expected_revision=1, now=NOW
    )
    await bot.click("save")
    assert "тариф изменился" in alert(bot).casefold()
    assert await offline(bot).binding(key) is None
    assert (await drafts.get(key)).metadata.title == "New concurrent title"
    await bot.click("back")
    assert "New concurrent title" in bot.card_text()


@pytest.mark.parametrize("exit_action", ["back", "close", "menu"])
async def test_exit_discards_preview_and_old_save_cannot_bind(app, exit_action):
    bot, _, _ = app
    key = await preview(bot)
    duplicate, message = bot.button_data("save"), bot.session.card_id
    if exit_action == "menu":
        await bot.text("/admin")
    else:
        await bot.click(exit_action)
    await bot.click("save", data=duplicate, message_id=message)
    assert await offline(bot).binding(key) is None
    assert await offline(bot).inputs.current(1, now=NOW) is None


async def test_absent_panel_configuration_has_a_working_return_and_no_selection(tmp_path):
    bot = await create_harness(tmp_path)
    key = await create(bot)
    await bot.click("groups")
    assert "ещё не настроено" in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh"}
    await bot.click("back")
    assert (await bot.view()).state.route == OFFER
    assert (await bot.view()).state.params["key"] == key
    assert await offline(bot).binding(key) is None


async def test_wrong_actor_and_lost_permission_cannot_confirm_group(app):
    bot, _, panel = app
    key = await preview(bot)
    save = bot.button_data("save")
    await bot.click("save", data=save, actor=User(id=200, first_name="Other", is_bot=False))
    changed = bot.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(bot.bot, bot.database, changed, bot.session, panel=panel)
    denied.updates = bot.updates
    await denied.click("save", data=save)
    assert await offline(bot).binding(key) is None


async def test_unavailable_native_group_does_not_create_selection_controls(app):
    bot, server, _ = app
    key = await create(bot)
    server.detail_failure = True
    await bot.click("groups")
    await bot.click("group_0")
    assert (await bot.view()).state.route == GROUPS
    assert alert(bot)
    assert await offline(bot).inputs.current(1, now=NOW) is None
    server.failure = True
    await bot.click("refresh")
    assert "Не удалось получить группы" in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh"}
    assert await offline(bot).binding(key) is None


async def test_removed_configuration_can_cancel_an_existing_unsaved_review(app):
    bot, _, _ = app
    key = await preview(bot)
    restarted = Harness(bot.bot, bot.database, bot.settings, bot.session)
    restarted.updates = bot.updates
    await restarted.click("save")
    assert (await restarted.view()).state.route == GROUP_FORM
    assert await offline(bot).binding(key) is None
    await restarted.click("back")
    assert (await restarted.view()).state.route == GROUPS
    assert "ещё не настроено" in restarted.card_text()
    assert await offline(bot).inputs.current(1, now=NOW) is None


async def test_current_facts_refresh_and_unknowns_are_not_substituted(app):
    bot, server, _ = app
    key = await preview(bot)
    await bot.click("save")
    original = await offline(bot).binding(key)
    server.detail_failure = True
    await bot.click("groups")
    assert "параметры группы сейчас не удалось подтвердить" in bot.card_text()
    assert "Локаций: 0" not in bot.card_text()
    assert await offline(bot).binding(key) == original


async def test_native_sql_fact_formatting_is_retained_in_group_review(app):
    bot, _, _ = app
    await create(bot)
    value = RichText("Group {name}", (Entity("bold", 0, 5),))
    await ContentRepository(bot.database).update("catalog.group.facts", value, 1)
    await bot.click("groups")
    await bot.click("group_0")
    message = bot.session.contents[bot.session.card_id]
    assert any(entity.type == "bold" and entity.length == 5 for entity in message.entities)
    assert "Group Exact group 00" in bot.card_text()


async def test_post_commit_presentation_failure_retains_one_binding_and_recovers(app, monkeypatch):
    bot, _, panel = app
    key = await preview(bot)
    transport = bot.session.make_request

    async def lost(client, method, timeout=None):
        result = await transport(client, method, timeout)
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError("Synthetic lost acknowledgement")
        return result

    monkeypatch.setattr(bot.session, "make_request", lost)
    with pytest.raises(TimeoutError):
        await bot.click("save")
    monkeypatch.setattr(bot.session, "make_request", transport)
    original = await offline(bot).binding(key)
    assert original.group_name == "Exact group 00"
    assert (await CatalogDrafts(bot.database).get(key)).revision == 2
    restarted = Harness(bot.bot, bot.database, bot.settings, bot.session, panel=panel)
    restarted.updates = bot.updates
    await directory(restarted)
    await restarted.click("offer_0")
    await restarted.click("groups")
    assert "Exact group 00" in restarted.card_text()
    assert await offline(bot).binding(key) == original


async def test_exact_unicode_long_name_is_retained_without_long_telegram_callbacks(app):
    bot, server, _ = app
    name = " Group Ω / " + "g" * 180
    server.names = [name]
    key = await create(bot)
    await bot.click("groups")
    assert (await bot.view()).state.actions["group_0"] == {"group_name": name}
    label = bot.session.markup.inline_keyboard[0][0].text
    assert "Group Ω /" in label
    assert label.endswith("…gggggg")
    assert len(label.encode("utf-16-le")) <= 84
    assert len(bot.button_data("group_0").encode()) <= 64
    await bot.click("group_0")
    assert name in bot.card_text()
    await bot.click("save")
    assert (await offline(bot).binding(key)).group_name == name
