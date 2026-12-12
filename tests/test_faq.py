"""FAQ behavior: formatting, stable routes, concurrency and complete subtree visibility."""

import asyncio
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.models import EntryDraft, FaqConflict, FaqInvalid, FaqUnavailable
from sui_bot.faq.repository import FaqRepository
from sui_bot.faq.routes import FaqRoutes
from sui_bot.faq.validation import validate_id, validate_route, validate_url
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate

NOW = datetime(2026, 12, 12, tzinfo=UTC)


@pytest.fixture
async def store(tmp_path: Path) -> FaqRepository:
    database = Database(tmp_path / "faq.sqlite")
    await migrate(database)
    return FaqRepository(database)


async def create(store, title="Page", parent=0, **kwargs):
    draft = EntryDraft(title, **kwargs)
    return await store.create(
        parent, draft, expected_revision=await store.current_revision(), now=NOW
    )


async def change(store, entry, **kwargs):
    values = {"title": entry.title, "body": entry.body, "url": entry.url, "enabled": entry.enabled}
    parent = kwargs.pop("parent", entry.parent_id)
    values.update(kwargs)
    return await store.update(
        entry.id,
        parent,
        EntryDraft(**values),
        expected_revision=await store.current_revision(),
        now=NOW + timedelta(seconds=1),
    )


async def test_fresh_faq_is_empty_and_restart_does_not_create_articles(store):
    page = await store.page()
    assert page.entry.id == 0
    assert page.entry.body.text == ""
    assert page.children == ()
    assert page.total_children == 0
    assert page.revision == 1
    assert await FaqRoutes(store.database).list() == ()
    await migrate(store.database)
    assert await store.page() == page


async def test_body_entities_and_exact_text_survive_save_rename_and_restart(store):
    body = RichText(
        "🌐 Guide\ncode",
        (
            Entity("bold", 3, 5),
            Entity("text_link", 3, 5, {"url": "https://example.test/guide"}),
            Entity("pre", 9, 4, {"language": "python"}),
        ),
    )
    entry = await create(store, body=body)
    assert entry.body == body
    renamed = await change(store, entry, title="Renamed")
    assert renamed.id == entry.id
    assert renamed.created_at == NOW
    assert renamed.updated_at > NOW
    reopened = FaqRepository(Database(store.database.path))
    assert (await reopened.get(entry.id)).body == body
    assert (await reopened.get(entry.id)).title == "Renamed"


async def test_root_text_is_versioned_and_intentionally_empty_is_preserved(store):
    body = RichText("Welcome", (Entity("italic", 0, 7),))
    await store.set_root(body, expected_revision=1, now=NOW)
    assert (await store.get(0)).body == body
    await store.set_root(RichText(""), expected_revision=2, now=NOW)
    await migrate(store.database)
    assert (await store.get(0)).body.text == ""
    assert await store.current_revision() == 3


async def test_hidden_parent_blocks_all_descendants_and_direct_routes_without_changing_children(
    store,
):
    parent = await create(store, "Parent")
    child = await create(store, "Child", parent.id)
    disabled = await create(store, "Disabled", parent.id, enabled=False)
    leaf = await create(store, "Leaf", child.id)
    routes = FaqRoutes(store.database)
    await routes.register(("connect",))
    await routes.bind("connect", leaf.id, expected_revision=await store.current_revision())
    await change(store, parent, enabled=False)
    assert (await store.page()).total_children == 0
    for identifier in (parent.id, child.id, leaf.id, disabled.id):
        with pytest.raises(FaqUnavailable):
            await store.get(identifier)
    assert await routes.resolve("connect") is None
    assert (await store.get(child.id, hidden=True)).enabled
    preview = await store.page(parent.id, hidden=True)
    assert preview.total_children == 2
    await change(store, parent, enabled=True)
    assert (await store.page(parent.id)).children == (child,)
    assert (await routes.resolve("connect")).id == leaf.id
    with pytest.raises(FaqUnavailable):
        await store.get(disabled.id)


async def test_sibling_pagination_and_reordering_include_individual_hidden_flags(store):
    entries = [await create(store, f"Page {index}", enabled=index != 3) for index in range(12)]
    first = await store.page(limit=5)
    second = await store.page(page=1, limit=5)
    final = await store.page(page=2, limit=5)
    assert first.total_children == 11
    assert [entry.id for entry in first.children + second.children + final.children] == [
        entry.id for entry in entries if entry.enabled
    ]
    order = tuple(entry.id for entry in reversed(entries))
    await store.reorder(0, order, expected_revision=await store.current_revision(), now=NOW)
    assert [entry.id for entry in (await store.page(hidden=True, limit=50)).children] == list(order)
    assert not (await store.get(entries[3].id, hidden=True)).enabled
    revision = await store.current_revision()
    with pytest.raises(ValueError):
        await store.reorder(0, order[:-1], expected_revision=revision, now=NOW)
    assert await store.current_revision() == revision


async def test_routes_are_explicit_stable_across_rename_and_never_rebound_by_titles(store):
    routes = FaqRoutes(store.database)
    entry = await create(store, "Connect")
    await routes.register(("connect", "payment"))
    revision = await store.current_revision()
    await routes.register(("connect", "payment"))
    assert await store.current_revision() == revision
    assert await routes.resolve("connect") is None
    assert await routes.resolve("not_registered") is None
    await routes.bind("connect", entry.id, expected_revision=revision)
    await change(store, entry, title="Completely different")
    assert (await routes.resolve("connect")).id == entry.id
    await routes.bind("connect", None, expected_revision=await store.current_revision())
    await routes.register(("connect",))
    await migrate(store.database)
    assert await routes.resolve("connect") is None
    assert [binding.key for binding in await routes.list()] == ["connect", "payment"]
    assert all(binding.entry_id is None for binding in await routes.list())


async def test_routes_allow_root_but_reject_link_targets_and_unregistered_bindings(store):
    routes = FaqRoutes(store.database)
    link = await create(store, url="https://example.test/guide")
    await routes.register(("connect",))
    revision = await store.current_revision()
    with pytest.raises(ValueError):
        await routes.bind("connect", link.id, expected_revision=revision)
    with pytest.raises(ValueError):
        await routes.bind("unknown", 0, expected_revision=revision)
    await routes.bind("connect", 0, expected_revision=revision)
    assert (await routes.resolve("connect")).id == 0


async def test_url_buttons_cannot_be_parents_or_page_targets(store):
    link = await create(store, url="http://example.test/guide")
    assert link.url == "http://example.test/guide"
    draft = EntryDraft("Child")
    revision = await store.current_revision()
    with pytest.raises(ValueError):
        await store.create(link.id, draft, expected_revision=revision, now=NOW)
    with pytest.raises(FaqUnavailable):
        await store.page(link.id)
    entry = await create(store)
    with pytest.raises(ValueError):
        await change(store, entry, parent=link.id)


async def test_cycles_orphans_and_converting_a_parent_or_route_to_url_roll_back(store):
    parent = await create(store)
    child = await create(store, parent=parent.id)
    before = await store.current_revision()
    with pytest.raises(FaqInvalid):
        await change(store, parent, parent=child.id)
    with pytest.raises(FaqInvalid):
        await change(store, parent, url="https://example.test")
    with pytest.raises(FaqUnavailable):
        await change(store, child, parent=999)
    assert await store.current_revision() == before
    assert (await store.get(parent.id)).parent_id == 0
    routes = FaqRoutes(store.database)
    await routes.register(("connect",))
    await routes.bind("connect", child.id, expected_revision=await store.current_revision())
    with pytest.raises(FaqInvalid):
        await change(store, child, url="tg://resolve?domain=example")


async def test_direct_sql_tree_guards_reject_cycles_and_root_deletion(store):
    parent = await create(store)
    child = await create(store, parent=parent.id)

    async def break_tree(sql, args):
        async with store.database.transaction() as connection:
            await connection.execute(sql, args)

    with pytest.raises(sqlite3.IntegrityError):
        await break_tree("UPDATE faq_entries SET parent_id=? WHERE id=?", (child.id, parent.id))
    with pytest.raises(sqlite3.IntegrityError):
        await break_tree("DELETE FROM faq_entries WHERE id=0", ())
    with pytest.raises(sqlite3.IntegrityError):
        await break_tree("UPDATE faq_entries SET parent_id=NULL WHERE id=?", (child.id,))


async def test_deleting_a_branch_cleans_routes_and_tombstones_content_atomically(store):
    parent = await create(store)
    child = await create(store, parent=parent.id)
    keep = await create(store, "Keep")
    routes = FaqRoutes(store.database)
    await routes.register(("connect", "payment"))
    await routes.bind("connect", child.id, expected_revision=await store.current_revision())
    await routes.bind("payment", keep.id, expected_revision=await store.current_revision())
    revision = await store.current_revision()
    async with (
        store.database.connect() as connection,
        connection.execute("SELECT body_key FROM faq_entries WHERE id=?", (child.id,)) as c,
    ):
        key = (await c.fetchone())[0]
    assert await store.delete(parent.id, expected_revision=revision) == 2
    assert await routes.resolve("connect") is None
    assert (await routes.resolve("payment")).id == keep.id
    with pytest.raises(FaqUnavailable):
        await store.get(child.id, hidden=True)
    content = ContentRepository(store.database)
    await content.seed({key: RichText("must not resurrect")})
    with pytest.raises(KeyError):
        await content.get(key)
    assert [entry.id for entry in (await store.page()).children] == [keep.id]


async def test_clear_preserves_intentional_empty_state_and_never_reuses_old_ids(store):
    routes = FaqRoutes(store.database)
    await routes.register(("connect",))
    entry = await create(store)
    await routes.bind("connect", entry.id, expected_revision=await store.current_revision())
    await store.set_root(
        RichText("Old root"), expected_revision=await store.current_revision(), now=NOW
    )
    await store.clear(expected_revision=await store.current_revision(), now=NOW)
    await migrate(store.database)
    await routes.register(("connect",))
    assert (await store.page()).children == ()
    assert (await store.page()).entry.body.text == ""
    assert await routes.resolve("connect") is None
    assert (await routes.list())[0].entry_id is None
    new = await create(store)
    assert new.id > entry.id
    revision = await store.current_revision()
    with pytest.raises(ValueError):
        await store.delete(0, expected_revision=revision)


async def test_stale_clear_delete_or_edit_cannot_touch_new_changes(store):
    entry = await create(store)
    revision = await store.current_revision()
    await create(store, "Added after preview")
    replacement = EntryDraft("Wrong")
    for action in (
        store.clear(expected_revision=revision, now=NOW),
        store.delete(entry.id, expected_revision=revision),
        store.update(entry.id, 0, replacement, expected_revision=revision, now=NOW),
    ):
        with pytest.raises(FaqConflict):
            await action
    assert (await store.page()).total_children == 2
    assert (await store.get(entry.id)).title == "Page"


async def test_concurrent_saves_have_one_winner_without_partial_content(store):
    entry = await create(store)
    revision = await store.current_revision()
    results = await asyncio.gather(
        store.update(
            entry.id,
            0,
            EntryDraft("One", RichText("Body one")),
            expected_revision=revision,
            now=NOW,
        ),
        store.update(
            entry.id,
            0,
            EntryDraft("Two", RichText("Body two")),
            expected_revision=revision,
            now=NOW,
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(value, FaqConflict) for value in results) == 1
    saved = await store.get(entry.id)
    assert (saved.title, saved.body.text) in {("One", "Body one"), ("Two", "Body two")}
    assert await store.current_revision() == revision + 1


async def test_tree_has_no_artificial_depth_limit_and_deletes_over_a_thousand_levels(store):
    async with store.database.transaction() as connection:
        for identifier in range(1, 1101):
            title, body = f"deep.{identifier}.title", f"deep.{identifier}.body"
            await connection.executemany(
                "INSERT INTO content(key,text) VALUES(?,?)",
                ((title, str(identifier)), (body, "")),
            )
            await connection.execute(
                "INSERT INTO faq_entries(id,parent_id,title_key,body_key,enabled,sort_order,"
                "created_at,updated_at) "
                "VALUES(?,?,?,?,1,0,0,0)",
                (identifier, identifier - 1, title, body),
            )
    assert (await store.get(1100)).title == "1100"
    assert await store.delete(1, expected_revision=await store.current_revision()) == 1100
    assert (await store.page()).total_children == 0


async def test_schema_three_upgrade_keeps_content_and_navigation_context(tmp_path):
    database = Database(tmp_path / "schema-three.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:3]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    content = ContentRepository(database)
    value = RichText("Before upgrade", (Entity("bold", 0, 6),))
    await content.seed({"existing": value})
    navigation = NavigationRepository(database)
    view = await navigation.create(
        1, 1, ViewState(route="user.profile", params={"page": 7}), now=NOW
    )
    await navigation.bind(view.token, 1, 1, 10, now=NOW)
    await migrate(database)
    assert await content.get("existing") == value
    action = await navigation.resolve(callback_data(view.token, "close"), 1, 1, 10, now=NOW)
    assert action.view.state.params == {"page": 7}
    assert (await FaqRepository(database).page()).children == ()
    async with database.transaction() as connection:
        async with connection.execute("PRAGMA foreign_key_check") as c:
            assert await c.fetchall() == []
        async with connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as c:
            versions = [(row[0], row[1]) for row in await c.fetchall()]
    assert versions == [(migration.version, migration.checksum) for migration in MIGRATIONS]


@pytest.mark.parametrize(
    "url", ["https://example.test/a?b=1#c", "http://example.test", "tg://resolve?domain=test"]
)
def test_valid_destinations_are_kept_exactly(url):
    draft = EntryDraft("Link", url=url)
    assert draft.url == url


@pytest.mark.parametrize(
    "url",
    [
        "",
        "https://",
        "tg://",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://example.test:bad",
        "https://example.test:0",
        "https://user:pass@example.test",
        "https://example.test/a b",
        "https://[broken",
        "https://example.test/\n",
    ],
)
def test_invalid_urls_are_rejected_before_creating_a_button(url):
    with pytest.raises(ValueError):
        validate_url(url)


@pytest.mark.parametrize("title", ["", "  ", "two\nlines", "x" * 257])
def test_invalid_titles_are_rejected_without_silent_truncation(title):
    with pytest.raises(ValueError):
        EntryDraft(title)


@pytest.mark.parametrize("identifier", [-1, True, 9_223_372_036_854_775_808])
def test_invalid_entry_ids_are_not_coerced(identifier):
    with pytest.raises(ValueError):
        validate_id(identifier)


@pytest.mark.parametrize("key", ["", "space key", "a/b", "A"])
def test_invalid_route_keys_are_rejected(key):
    with pytest.raises(ValueError):
        validate_route(key)


@pytest.mark.parametrize("page,limit", [(-1, 10), (True, 10), (0, 0), (0, 51), (0, True)])
async def test_invalid_pagination_is_rejected(store, page, limit):
    with pytest.raises(ValueError):
        await store.page(page=page, limit=limit)


async def test_invalid_revisions_and_root_update_are_rejected(store):
    draft = EntryDraft("Page")
    for value in (0, True):
        with pytest.raises(ValueError):
            await store.create(0, draft, expected_revision=value, now=NOW)
    with pytest.raises(ValueError):
        await store.update(0, 0, draft, expected_revision=1, now=NOW)
    with pytest.raises(ValueError):
        EntryDraft("Page", enabled="yes")
