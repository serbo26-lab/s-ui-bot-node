"""One selector serves the actual admin interface and the public FAQ."""

import pytest

from sui_bot.faq import instructions
from sui_bot.faq.models import EntryDraft, FaqInvalid
from sui_bot.faq.routes import FaqRoutes
from sui_bot.prototype.composition import compose
from tests.support.telegram_app import NOW


async def article(bot, title, parent=0, **kwargs):
    return await bot.faq.create(
        parent,
        EntryDraft(title, **kwargs),
        expected_revision=await bot.faq.current_revision(),
        now=NOW,
    )


async def open_list(bot):
    await bot.text("/admin")
    await bot.click("interface")
    await bot.click("instructions")


async def test_selector_approval_reorder_restart_clear_and_cancel(admin):
    for i in range(10):
        await article(admin, str(i))
    await open_list(admin)
    for name in ("next", "choose_0", "previous", "choose_2", "choose_0", "choose_2", "preview"):
        await admin.click(name)
    assert await instructions.published(admin.database) == {}
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.click("save")
    assert list((await instructions.published(admin.database)).values()) == ["8", "0"]
    for name in ("clear", "preview", "back"):
        await admin.click(name)
    assert len(await instructions.published(admin.database)) == 2
    assert (await admin.view()).state.params["interface"]
    for name in ("instructions", "clear", "preview", "save", "back", "back"):
        await admin.click(name)
    assert await instructions.published(admin.database) == {}
    assert "interface" in (await admin.view()).state.actions


@pytest.mark.parametrize("remove", ["clear", "choose_0"])
async def test_remove_last_shortcut_directly_without_deleting_the_article(admin, remove):
    page = await article(admin, "Guide")
    await open_list(admin)
    await admin.click("choose_0")
    await admin.click("save")
    await admin.click(remove)
    assert "Инструкции не выбраны" in admin.card_text(focused=True)
    assert await instructions.published(admin.database) == {page.id: "Guide"}
    await admin.click("save")
    await admin.click("refresh")
    assert "save" not in (await admin.view()).state.actions
    assert await instructions.published(admin.database) == {}
    assert (await instructions.snapshot(admin.database)).titles == {page.id: "Guide"}


async def test_routes_confirmation_rename_ancestor_and_deletion(admin):
    parent = await article(admin, "Parent")
    child = await article(admin, "Child", parent.id)
    await article(admin, "Link", url="https://example.test")
    await open_list(admin)
    assert "choose_2" not in (await admin.view()).state.actions
    routes = FaqRoutes(admin.database)
    for name in ("choose_1", "preview", "save", "bindings", "route_0", "choose_2", "preview"):
        await admin.click(name)
    assert await routes.resolve("connect") is None
    await admin.click("save")
    assert (await routes.resolve("connect")).id == child.id
    await admin.faq.update(
        parent.id,
        0,
        EntryDraft("Parent", enabled=False),
        expected_revision=await admin.faq.current_revision(),
        now=NOW,
    )
    assert await routes.resolve("connect") is None
    assert await instructions.published(admin.database) == {}
    assert (await instructions.snapshot(admin.database)).selected == (child.id,)
    await admin.faq.update(
        parent.id,
        0,
        EntryDraft("Renamed"),
        expected_revision=await admin.faq.current_revision(),
        now=NOW,
    )
    assert await instructions.published(admin.database) == {child.id: "Child"}
    await admin.faq.delete(parent.id, expected_revision=await admin.faq.current_revision())
    assert (await instructions.snapshot(admin.database)).selected == ()
    assert await routes.resolve("connect") is None


async def test_conflict_requires_refresh_and_rejects_url_leaf(admin):
    await article(admin, "Guide")
    await open_list(admin)
    await admin.click("choose_0")
    await admin.click("preview")
    link = await article(admin, "Link", url="https://example.test")
    await admin.click("save")
    assert await instructions.published(admin.database) == {}
    revision = await admin.faq.current_revision()
    with pytest.raises(FaqInvalid):
        await instructions.replace(admin.database, (link.id,), revision)
    await admin.click("refresh")
    assert not (await admin.view()).state.params["ids"]


@pytest.mark.parametrize("name", ["welcome", "reminders"])
async def test_interface_shortcuts_restore_actual_parent(admin, name):
    await admin.text("/admin")
    await admin.click("interface")
    await admin.click(name)
    await admin.click("back")
    assert (await admin.view()).state.params == {"interface": True}
