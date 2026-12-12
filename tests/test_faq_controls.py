"""Tree metadata operations do not rewrite content or ignore stale versions."""

import asyncio

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.models import FaqConflict
from tests.support.telegram_app import NOW


async def test_settings_distinguish_own_visibility_from_hidden_ancestors(admin):
    parent = await admin.article("Parent", enabled=False)
    child = await admin.article("Child", parent=parent.id)
    await admin.article("Link", parent=child.id, url="https://example.test")
    root = await admin.faq.settings(0)
    assert root.branch_size == 4
    assert not root.can_move_up
    assert not root.can_move_down
    settings = await admin.faq.settings(child.id)
    assert settings.entry.enabled
    assert not settings.visible
    assert settings.branch_size == 2
    await admin.faq.set_enabled(parent.id, True, expected_revision=settings.revision, now=NOW)
    assert (await admin.faq.settings(child.id)).visible


async def test_visibility_preserves_formatted_content_and_child_flags(admin):
    body = RichText("Body", (Entity("italic", 0, 4),))
    parent = await admin.article("Parent", body=body)
    child = await admin.article("Child", parent=parent.id, enabled=False)
    async with (
        admin.database.connect() as connection,
        connection.execute("SELECT key,revision FROM content ORDER BY key") as cursor,
    ):
        before = list(await cursor.fetchall())
    await admin.faq.set_enabled(parent.id, False, expected_revision=3, now=NOW)
    await admin.faq.set_enabled(parent.id, True, expected_revision=4, now=NOW)
    assert (await admin.faq.get(parent.id)).body == body
    assert not (await admin.faq.get(child.id, hidden=True)).enabled
    async with (
        admin.database.connect() as connection,
        connection.execute("SELECT key,revision FROM content ORDER BY key") as cursor,
    ):
        after = list(await cursor.fetchall())
    assert [tuple(row) for row in before] == [tuple(row) for row in after]


async def test_shift_includes_hidden_and_url_entries_and_resolves_imported_order_ties(admin):
    first = await admin.article("First")
    second = await admin.article("Hidden", enabled=False)
    third = await admin.article("Link", url="https://example.test")
    async with admin.database.transaction() as connection:
        await connection.execute("UPDATE faq_entries SET sort_order=0 WHERE parent_id=0")
    await admin.faq.shift(second.id, 1, expected_revision=4, now=NOW)
    assert [entry.id for entry in (await admin.faq.page(hidden=True)).children] == [
        first.id,
        third.id,
        second.id,
    ]
    assert [entry.id for entry in (await admin.faq.page()).children] == [first.id, third.id]
    settings = await admin.faq.settings(second.id)
    assert settings.can_move_up
    assert not settings.can_move_down
    await admin.faq.shift(second.id, -1, expected_revision=5, now=NOW)
    assert [entry.id for entry in (await admin.faq.page(hidden=True)).children] == [
        first.id,
        second.id,
        third.id,
    ]


async def test_boundary_and_stale_changes_roll_back_the_revision(admin):
    only = await admin.article("Only")
    with pytest.raises(ValueError, match="boundary"):
        await admin.faq.shift(only.id, -1, expected_revision=2, now=NOW)
    assert await admin.faq.current_revision() == 2
    await admin.faq.set_enabled(only.id, False, expected_revision=2, now=NOW)
    with pytest.raises(FaqConflict):
        await admin.faq.set_enabled(only.id, True, expected_revision=2, now=NOW)
    assert not (await admin.faq.get(only.id, hidden=True)).enabled


async def test_competing_metadata_changes_commit_only_the_winning_revision(admin):
    first = await admin.article("First")
    second = await admin.article("Second")
    results = await asyncio.gather(
        admin.faq.shift(second.id, -1, expected_revision=3, now=NOW),
        admin.faq.set_enabled(first.id, False, expected_revision=3, now=NOW),
        return_exceptions=True,
    )
    assert sum(result is None for result in results) == 1
    assert sum(isinstance(result, FaqConflict) for result in results) == 1
    assert await admin.faq.current_revision() == 4


@pytest.mark.parametrize("entry_id,offset", [(0, 1), (1, 0), (1, True), (1, 2)])
async def test_invalid_moves_never_change_the_tree(admin, entry_id, offset):
    await admin.article("Entry")
    with pytest.raises(ValueError):
        await admin.faq.shift(entry_id, offset, expected_revision=2, now=NOW)
    assert await admin.faq.current_revision() == 2


@pytest.mark.parametrize("entry_id,enabled", [(0, False), (1, 0), (1, "false")])
async def test_visibility_requires_a_non_root_target_and_explicit_boolean(admin, entry_id, enabled):
    await admin.article("Entry")
    with pytest.raises(ValueError):
        await admin.faq.set_enabled(entry_id, enabled, expected_revision=2, now=NOW)
    assert await admin.faq.current_revision() == 2
