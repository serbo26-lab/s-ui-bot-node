"""Exercise the assembled aiogram routing against real SQL and a local Bot API transport."""

from unittest.mock import AsyncMock

import pytest
from aiogram.types import CallbackQuery, Chat, Message, MessageEntity, User

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.editing.models import EditPhase
from sui_bot.faq.models import EntryDraft
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.composition import compose
from sui_bot.telegram.faq.editing.params import DRAFT, MANAGE
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher
from tests.support.telegram_app import NOW, OWNER


async def test_root_edit_preserves_entities_and_only_publishes_after_save(admin):
    await admin.manage()
    card_id = admin.session.card_id
    await admin.click("body")
    assert (await admin.view()).state.route == DRAFT
    text = "🌐 Guide\ncode"
    entities = [
        MessageEntity(type="bold", offset=3, length=5),
        MessageEntity(type="pre", offset=9, length=4, language="python"),
    ]
    await admin.text(text, entities=entities)
    draft = await admin.edits.active(1, now=NOW)
    assert draft.phase == EditPhase.PREVIEW
    expected = RichText(text, (Entity("bold", 3, 5), Entity("pre", 9, 4, {"language": "python"})))
    assert draft.body == expected
    assert (await admin.faq.get(0)).body.text == ""
    assert admin.session.card_id == card_id
    await admin.click("save")
    assert (await admin.faq.get(0)).body == expected
    assert (await admin.view()).state.route == MANAGE
    assert await admin.edits.active(1, now=NOW) is None
    await admin.text("❓ FAQ")
    assert (await admin.view()).state.route == "faq.browse"


async def test_create_page_body_then_nested_link_and_back_to_exact_parent(admin):
    await admin.manage()
    await admin.click("add_page")
    assert "empty" not in (await admin.view()).state.actions
    assert "save" not in (await admin.view()).state.actions
    await admin.text("Android")
    await admin.click("body")
    await admin.text("Install the application")
    await admin.click("save")
    parent = (await admin.faq.page()).children[0]
    assert (await admin.view()).state.params["entry_id"] == parent.id
    await admin.click("add_link")
    await admin.text("Download")
    assert "save" not in (await admin.view()).state.actions
    await admin.click("url")
    await admin.text("https://example.test/download")
    await admin.click("save")
    child = (await admin.faq.page(parent.id)).children[0]
    assert child.url == "https://example.test/download"
    assert (await admin.view()).state.params["entry_id"] == child.id
    assert "body" not in (await admin.view()).state.actions
    assert "add_page" not in (await admin.view()).state.actions
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == parent.id
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == 0


async def test_router_accepts_input_after_restart_but_commands_and_menus_cancel_it(admin):
    await admin.manage()
    await admin.click("body")
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.text("After restart")
    assert (await admin.edits.active(1, now=NOW)).body.text == "After restart"
    await admin.click("body")
    await admin.text("/faq")
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.view()).state.route == "faq.browse"
    await admin.text("🛠 Администратор")
    await admin.click("interface")
    await admin.click("faq")
    await admin.click("body")
    await admin.text("📱 Мои подписки")
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == ""


async def test_cancel_and_close_never_publish_preview_and_expired_draft_can_close(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("Discarded")
    await admin.click("back")
    assert (await admin.view()).state.route == MANAGE
    assert (await admin.faq.get(0)).body.text == ""
    await admin.click("body")
    async with admin.database.transaction() as connection:
        await connection.execute("UPDATE faq_edit_drafts SET expires_at=created_at+1")
    await admin.click("close")
    assert admin.session.calls[-2].__api_method__ == "deleteMessage"
    assert (await admin.faq.get(0)).body.text == ""


async def test_stale_save_and_other_administrator_edit_do_not_overwrite(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("My change")
    await admin.faq.set_root(RichText("Other change"), expected_revision=1, now=NOW)
    await admin.click("save")
    assert admin.session.calls[-1].show_alert is True
    assert (await admin.faq.get(0)).body.text == "Other change"
    assert (await admin.edits.active(1, now=NOW)).body.text == "My change"
    await admin.click("back")
    await admin.click("body")
    await admin.click("empty")
    await admin.click("save")
    assert (await admin.faq.get(0)).body.text == ""


async def test_revoked_role_and_foreign_actor_cannot_use_admin_callback(admin):
    await admin.manage()
    view = await admin.view()
    callback = callback_data(view.token, "body")
    outsider = User(id=2, is_bot=False, first_name="Other")
    await admin.click("body", data=callback, actor=outsider)
    assert await admin.edits.active(1, now=NOW) is None
    admin.settings = admin.settings.model_copy(update={"administrators": (2,)})
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.click("body", data=callback)
    assert await admin.edits.active(1, now=NOW) is None


async def test_management_pagination_renaming_and_back_retains_the_original_page(admin):
    for index in range(12):
        await admin.faq.create(0, EntryDraft(f"Page {index}"), expected_revision=index + 1, now=NOW)
    await admin.manage()
    await admin.click("next")
    assert (await admin.view()).state.params["children_page"] == 1
    selected = (await admin.faq.page(page=1)).children[0]
    await admin.click("open_" + str(selected.id))
    await admin.click("title")
    await admin.text("Renamed")
    await admin.click("save")
    assert (await admin.faq.get(selected.id)).title == "Renamed"
    await admin.click("back")
    assert (await admin.view()).state.params["children_page"] == 1
    await admin.click("previous")
    assert (await admin.view()).state.params["children_page"] == 0


async def test_long_formatted_preview_paginates_without_changing_original_content(admin):
    await admin.manage()
    await admin.click("body")
    value = "x" * 4000
    await admin.text(value, entities=[MessageEntity(type="bold", offset=0, length=4000)])
    await admin.click("next")
    assert (await admin.view()).state.params["text_page"] == 1
    await admin.click("previous")
    await admin.click("save")
    assert (await admin.faq.get(0)).body == RichText(value, (Entity("bold", 0, 4000),))


async def test_old_draft_callbacks_do_not_cancel_a_new_draft_and_invalid_input_is_retained(admin):
    await admin.manage()
    await admin.click("body")
    original = await admin.view()
    old = callback_data(original.token, "close")
    await admin.text("/admin")
    await admin.click("interface")
    await admin.click("faq")
    await admin.click("add_page")
    current = await admin.edits.active(1, now=NOW)
    await admin.click("close", data=old)
    assert (await admin.edits.active(1, now=NOW)).id == current.id
    await admin.text("\n")
    assert (await admin.edits.active(1, now=NOW)).phase == EditPhase.INPUT
    assert (await admin.faq.page()).total_children == 0


async def test_origin_load_restores_context_but_never_reactivates_superseded_buttons(admin):
    await admin.manage()
    old = await admin.view()
    await admin.click("body")
    nav = NavigationRepository(admin.database)
    origin = await nav.origin(old.token, 1, 1, now=NOW, administrator=True)
    assert origin.state.route == MANAGE
    old_callback = callback_data(old.token, "close")
    with pytest.raises(NavigationUnavailable):
        await nav.resolve(old_callback, 1, 1, origin.message_id, now=NOW, administrator=True)


async def test_navigation_in_another_card_ends_draft_input_without_publishing(admin):
    entry = await admin.faq.create(0, EntryDraft("Article"), expected_revision=1, now=NOW)
    await admin.text("/faq")
    public = await admin.view()
    await admin.manage()
    await admin.click("body")
    await admin.click(
        "open_" + str(entry.id),
        data=callback_data(public.token, "open_" + str(entry.id)),
        message_id=public.message_id,
    )
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == ""
    assert (await admin.view()).state.route == "faq.browse"


async def test_route_authorization_does_not_depend_only_on_the_stored_admin_flag(admin):
    navigation = NavigationRepository(admin.database)
    view = await navigation.create(1, 1, ViewState(route="protected"), now=NOW)
    await navigation.bind(view.token, 1, 1, 1000, now=NOW)
    controller = NavigationController(
        ScreenPublisher(admin.bot, navigation),
        ContentRepository(admin.database),
        ActorLocks(),
        lambda actor: True,
        lambda actor: False,
    )
    handler = AsyncMock(return_value=None)
    controller.register("protected", handler, requires_admin=True)
    with pytest.raises(ValueError):
        controller.register("protected", handler)
    query = CallbackQuery(
        id="role",
        from_user=OWNER,
        chat_instance="test",
        data=callback_data(view.token, "close"),
        message=Message(message_id=1000, date=NOW, chat=Chat(id=1, type="private")),
    ).as_(admin.bot)
    await controller.callback(query)
    handler.assert_not_awaited()
    assert admin.session.calls[-1].show_alert is True
    controller.administrator = lambda actor: True
    await controller.callback(query)
    handler.assert_awaited_once()
