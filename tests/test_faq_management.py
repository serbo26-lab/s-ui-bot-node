"""Administrative settings and confirmation behavior through the real application routers."""

import pytest
from aiogram.types import User
from pydantic import ValidationError

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.models import FaqUnavailable
from sui_bot.faq.routes import FaqRoutes
from sui_bot.navigation.callbacks import callback_data
from sui_bot.prototype.composition import compose
from sui_bot.telegram.faq.editing.params import CONFIRM, MANAGE, SETTINGS, ConfirmParams
from tests.support.telegram_app import NOW


async def test_hidden_branch_remains_editable_and_reenabling_preserves_child_flags(admin):
    parent = await admin.article("Parent")
    child = await admin.article("Child", parent=parent.id, enabled=False)
    await admin.manage()
    await admin.click("open_" + str(parent.id))
    assert any(
        button.text == "Скрыто · Child"
        for row in admin.session.markup.inline_keyboard
        for button in row
    )
    await admin.click("settings")
    assert (await admin.view()).state.route == SETTINGS
    await admin.click("visibility")
    assert (await admin.faq.page()).children == ()
    assert "Этот раздел скрыт" in admin.card_text()
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == parent.id
    await admin.click("open_" + str(child.id))
    await admin.click("settings")
    await admin.click("visibility")
    assert "скрыт один из родительских" in admin.card_text()
    assert (await admin.faq.get(child.id, hidden=True)).enabled
    await admin.click("back")
    await admin.click("back")
    await admin.click("settings")
    await admin.click("visibility")
    assert (await admin.faq.settings(child.id)).visible


async def test_adjacent_order_controls_follow_current_position_and_duplicate_click_is_inert(admin):
    first = await admin.article("First")
    second = await admin.article("Second", enabled=False)
    await admin.manage()
    await admin.click("open_" + str(first.id))
    await admin.click("settings")
    assert "up" not in (await admin.view()).state.actions
    previous = admin.button_data("down")
    await admin.click("down")
    assert [entry.id for entry in (await admin.faq.page(hidden=True)).children] == [
        second.id,
        first.id,
    ]
    assert "down" not in (await admin.view()).state.actions
    await admin.click("down", data=previous)
    assert admin.session.calls[-1].show_alert is True
    assert await admin.faq.current_revision() == 4
    await admin.click("up")
    assert [entry.id for entry in (await admin.faq.page(hidden=True)).children] == [
        first.id,
        second.id,
    ]
    await admin.click("back")
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == 0


async def test_delete_requires_confirmation_survives_restart_and_returns_to_original_list_page(
    admin,
):
    roots = [await admin.article(f"Page {index}") for index in range(12)]
    selected = roots[10]
    child = await admin.article("Child", parent=selected.id)
    routes = FaqRoutes(admin.database)
    await routes.register(("connect",))
    await routes.bind("connect", child.id, expected_revision=await admin.faq.current_revision())
    await admin.manage()
    await admin.click("next")
    await admin.click("open_" + str(selected.id))
    await admin.click("settings")
    revision = await admin.faq.current_revision()
    await admin.click("delete")
    assert (await admin.view()).state.route == CONFIRM
    assert "Вложенных разделов и кнопок: 1" in admin.card_text()
    assert await admin.faq.current_revision() == revision
    assert (await routes.resolve("connect")).id == child.id
    await admin.click("back")
    assert (await admin.view()).state.route == SETTINGS
    await admin.click("delete")
    old_confirmation = admin.button_data("confirm")
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.click("confirm")
    result = await admin.view()
    assert result.state.route == MANAGE
    assert result.state.params["entry_id"] == 0
    assert result.state.params["children_page"] == 1
    assert await routes.resolve("connect") is None
    with pytest.raises(FaqUnavailable):
        await admin.faq.get(child.id, hidden=True)
    await admin.click("confirm", data=old_confirmation)
    assert (await admin.faq.page()).total_children == 11


async def test_delete_last_item_clamps_return_page_and_close_does_not_repeat_delete(admin):
    roots = [await admin.article(f"Page {index}") for index in range(11)]
    await admin.manage()
    await admin.click("next")
    await admin.click("open_" + str(roots[-1].id))
    await admin.click("settings")
    await admin.click("delete")
    await admin.click("confirm")
    assert (await admin.view()).state.params["children_page"] == 0
    await admin.click("close")
    assert (await admin.faq.page()).total_children == 10


async def test_clear_requires_its_own_confirmation_and_does_not_restore_default_content(admin):
    await admin.faq.set_root(
        RichText("Root", (Entity("bold", 0, 4),)), expected_revision=1, now=NOW
    )
    entry = await admin.article("Guide")
    routes = FaqRoutes(admin.database)
    await routes.register(("connect",))
    await routes.bind("connect", entry.id, expected_revision=await admin.faq.current_revision())
    await admin.manage()
    await admin.click("settings")
    assert "visibility" not in (await admin.view()).state.actions
    assert "up" not in (await admin.view()).state.actions
    assert "down" not in (await admin.view()).state.actions
    await admin.click("clear")
    assert "Очистить весь FAQ?" in admin.card_text()
    assert (await admin.faq.get(0)).body.text == "Root"
    await admin.click("back")
    assert (await admin.faq.page()).total_children == 1
    await admin.click("clear")
    await admin.click("confirm")
    assert (await admin.view()).state.route == MANAGE
    assert (await admin.faq.page()).children == ()
    assert (await admin.faq.get(0)).body == RichText("")
    assert [(binding.key, binding.entry_id) for binding in await routes.list()] == [
        ("connect", None)
    ]


async def test_changed_tree_rejects_stale_confirmation_and_keeps_all_content(admin):
    entry = await admin.article("Guide")
    await admin.manage()
    await admin.click("settings")
    await admin.click("clear")
    await admin.article("Other administrator's page")
    await admin.click("confirm")
    assert admin.session.calls[-1].show_alert is True
    assert "FAQ изменился" in admin.session.calls[-1].text
    assert (await admin.faq.get(entry.id)).title == "Guide"
    assert (await admin.faq.page()).total_children == 2
    await admin.click("back")
    await admin.click("refresh")
    assert (await admin.view()).state.route == SETTINGS


async def test_deleted_target_during_confirmation_is_reported_without_touching_other_entries(admin):
    entry = await admin.article("Guide")
    await admin.article("Kept")
    await admin.manage()
    await admin.click("open_" + str(entry.id))
    await admin.click("settings")
    await admin.faq.delete(entry.id, expected_revision=3)
    await admin.click("delete")
    assert "раздел уже недоступен" in admin.session.calls[-1].text
    await admin.click("close")
    assert (await admin.faq.page()).children[0].title == "Kept"


async def test_current_role_and_owner_are_checked_before_destructive_confirmation(admin):
    await admin.article("Kept")
    await admin.manage()
    await admin.click("settings")
    await admin.click("clear")
    view = await admin.view()
    data = callback_data(view.token, "confirm")
    await admin.click("confirm", data=data, actor=User(id=2, is_bot=False, first_name="Other"))
    admin.settings = admin.settings.model_copy(update={"administrators": (2,)})
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.click("confirm", data=data)
    assert (await admin.faq.page()).total_children == 1


async def test_url_button_can_be_deleted_and_closing_confirmation_does_not_delete_it(admin):
    link = await admin.article("Website", url="https://example.test")
    await admin.manage()
    await admin.click("open_" + str(link.id))
    await admin.click("settings")
    await admin.click("delete")
    await admin.click("close")
    assert (await admin.faq.get(link.id)).url == "https://example.test"
    await admin.manage()
    await admin.click("open_" + str(link.id))
    await admin.click("settings")
    await admin.click("delete")
    await admin.click("confirm")
    assert (await admin.faq.page()).children == ()


async def test_stale_visibility_action_cannot_reverse_a_later_administrators_decision(admin):
    entry = await admin.article("Guide")
    await admin.manage()
    await admin.click("open_" + str(entry.id))
    await admin.click("settings")
    await admin.faq.set_enabled(entry.id, False, expected_revision=2, now=NOW)
    await admin.click("visibility")
    assert "FAQ изменился" in admin.session.calls[-1].text
    assert not (await admin.faq.get(entry.id, hidden=True)).enabled
    await admin.click("refresh")
    assert "Этот раздел скрыт" in admin.card_text()
    await admin.click("visibility")
    assert (await admin.faq.get(entry.id)).enabled


@pytest.mark.parametrize("entry_id,operation", [(0, "delete"), (1, "clear")])
def test_destructive_preview_cannot_change_its_target_type(entry_id, operation):
    with pytest.raises(ValidationError):
        ConfirmParams(entry_id=entry_id, revision=1, operation=operation, return_token="a" * 24)
