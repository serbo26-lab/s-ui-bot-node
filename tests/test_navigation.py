"""Restart, ownership, stale buttons and bounded cleanup for shared navigation."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from sui_bot.navigation.callbacks import callback_data, parse_callback
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate

NOW = datetime(2026, 12, 12, tzinfo=UTC)


@pytest.fixture
async def store(tmp_path: Path) -> NavigationRepository:
    database = Database(tmp_path / "navigation.sqlite")
    await migrate(database)
    return NavigationRepository(database)


async def bound(store, state=None, *, actor=1, message=10, parent=None, admin=False, lifetime=None):
    options = {"lifetime": lifetime} if lifetime is not None else {}
    view = await store.create(
        actor,
        actor,
        state
        or ViewState(route="catalog.list", params={"page": 3}, actions={"open": {"id": "offer"}}),
        now=NOW,
        parent_token=parent,
        requires_admin=admin,
        administrator=admin,
        **options,
    )
    await store.bind(view.token, actor, actor, message, now=NOW, administrator=admin)
    return view


def test_callbacks_fit_telegram_independently_of_route_payload():
    data = callback_data("x" * 24, "a" * 24)
    assert len(data.encode()) == 53
    assert parse_callback(data) == ("x" * 24, "a" * 24)


@pytest.mark.parametrize("data", ["", "nav:x:open", "demo:other", "nav:" + "x" * 24 + ":a:extra"])
def test_invalid_callback_wire_format_is_rejected(data):
    with pytest.raises(NavigationUnavailable):
        parse_callback(data)


@pytest.mark.parametrize(
    "token,action", [("short", "open"), ("x" * 24, "x" * 25), ("x" * 24, "тест")]
)
def test_invalid_callback_construction_is_rejected(token, action):
    with pytest.raises(ValueError):
        callback_data(token, action)


async def test_restart_restores_exact_search_filter_page_and_parent(store):
    state = ViewState(
        route="admin.users.list",
        params={"filter": "all", "page": 7, "query": "@Renamed"},
        actions={"profile": {"tgid": 100}},
    )
    source = await bound(store, state, admin=True)
    child = await bound(
        store,
        ViewState(route="admin.users.profile", params={"tgid": 100}),
        parent=source.token,
        message=11,
        admin=True,
    )
    reopened = NavigationRepository(Database(store.database.path))
    restored = await reopened.parent(
        callback_data(child.token, "back"), 1, 1, 11, now=NOW, administrator=True
    )
    assert restored.state == state
    assert restored.message_id == 10
    assert "Renamed" not in repr(restored)
    action = await reopened.resolve(
        callback_data(source.token, "profile"), 1, 1, 10, now=NOW, administrator=True
    )
    assert action.params == {"tgid": 100}


@pytest.mark.parametrize(
    "actor,chat,message,admin", [(2, 2, 10, False), (1, 2, 10, False), (1, 1, 11, False)]
)
async def test_foreign_actor_chat_and_message_cannot_reuse_a_reference(
    store, actor, chat, message, admin
):
    view = await bound(store)
    with pytest.raises(NavigationUnavailable):
        await store.resolve(
            callback_data(view.token, "open"), actor, chat, message, now=NOW, administrator=admin
        )


async def test_role_revocation_rejects_old_admin_cards_and_new_children(store):
    view = await bound(store, admin=True)
    data = callback_data(view.token, "open")
    with pytest.raises(NavigationUnavailable):
        await store.resolve(data, 1, 1, 10, now=NOW, administrator=False)
    state = ViewState(route="user.profile")
    with pytest.raises(NavigationUnavailable):
        await store.create(1, 1, state, now=NOW, parent_token=view.token)
    with pytest.raises(NavigationUnavailable):
        await store.create(1, 1, state, now=NOW, requires_admin=True)


async def test_expired_and_unknown_references_have_the_same_public_failure(store):
    view = await bound(store, lifetime=timedelta(seconds=1))
    expired_at = NOW + timedelta(seconds=1)
    for token in (view.token, "z" * 24):
        data = callback_data(token, "open")
        with pytest.raises(NavigationUnavailable, match="Navigation is unavailable"):
            await store.resolve(data, 1, 1, 10, now=expired_at)


async def test_binding_is_idempotent_but_cannot_be_moved_to_another_message(store):
    view = await store.create(1, 1, ViewState(route="faq.root"), now=NOW)
    data = callback_data(view.token, "close")
    with pytest.raises(NavigationUnavailable):
        await store.resolve(data, 1, 1, 10, now=NOW)
    await store.bind(view.token, 1, 1, 10, now=NOW)
    await store.bind(view.token, 1, 1, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.bind(view.token, 1, 1, 11, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.bind(view.token, 2, 2, 10, now=NOW)


async def test_unbound_or_foreign_parent_is_never_attached(store):
    pending = await store.create(1, 1, ViewState(route="faq.root"), now=NOW)
    state = ViewState(route="faq.article")
    with pytest.raises(NavigationUnavailable):
        await store.create(1, 1, state, now=NOW, parent_token=pending.token)
    foreign = await bound(store, actor=2)
    with pytest.raises(NavigationUnavailable):
        await store.create(1, 1, state, now=NOW, parent_token=foreign.token)


async def test_unknown_actions_and_back_on_a_root_are_inert(store):
    view = await bound(store)
    for action in ("delete_all", "back"):
        with pytest.raises(NavigationUnavailable):
            await store.resolve(callback_data(view.token, action), 1, 1, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.parent(callback_data(view.token, "close"), 1, 1, 10, now=NOW)


async def test_close_only_invalidates_its_own_display_context(store):
    one = await bound(store)
    two = await bound(store, message=11)
    with pytest.raises(NavigationUnavailable):
        await store.close(callback_data(one.token, "open"), 1, 1, 10, now=NOW)
    await store.close(callback_data(one.token, "close"), 1, 1, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.resolve(callback_data(one.token, "open"), 1, 1, 10, now=NOW)
    surviving = await store.resolve(callback_data(two.token, "open"), 1, 1, 11, now=NOW)
    assert surviving.view.token == two.token


async def test_concurrent_close_is_claimed_by_one_call(store):
    view = await bound(store)
    data = callback_data(view.token, "close")
    results = await asyncio.gather(
        store.close(data, 1, 1, 10, now=NOW),
        store.close(data, 1, 1, 10, now=NOW),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    assert sum(isinstance(value, NavigationUnavailable) for value in results) == 1


async def test_old_button_payload_does_not_change_with_a_new_draft_or_mutated_dictionary(store):
    state = ViewState(
        route="admin.content.preview", actions={"save": {"draft_id": "old", "revision": 1}}
    )
    view = await bound(store, state, admin=True)
    state.actions["save"]["draft_id"] = "new"
    await bound(
        store,
        ViewState(route="admin.content.preview", actions={"save": {"draft_id": "new"}}),
        message=11,
        admin=True,
    )
    result = await store.resolve(
        callback_data(view.token, "save"), 1, 1, 10, now=NOW, administrator=True
    )
    assert result.params == {"draft_id": "old", "revision": 1}
    assert view.state.actions["save"]["draft_id"] == "old"


async def test_replacing_one_message_invalidates_old_buttons_but_preserves_back_context(store):
    source = await bound(store)
    current = await bound(
        store,
        ViewState(route="faq.article", actions={"open": {"page": 2}}),
        parent=source.token,
        message=10,
    )
    old_data = callback_data(source.token, "open")
    with pytest.raises(NavigationUnavailable):
        await store.resolve(old_data, 1, 1, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.bind(source.token, 1, 1, 10, now=NOW)
    parent = await store.parent(callback_data(current.token, "back"), 1, 1, 10, now=NOW)
    assert parent.state.route == "catalog.list"
    assert parent.state.params == {"page": 3}


async def test_unknown_context_version_is_rejected_without_showing_private_state(store):
    view = await bound(store)
    async with store.database.transaction() as connection:
        await connection.execute(
            "UPDATE navigation_views SET state_json=? WHERE token=?",
            (
                json.dumps({"version": 2, "route": "faq.root", "params": {"query": "private"}}),
                view.token,
            ),
        )
    with pytest.raises(NavigationUnavailable) as error:
        await store.resolve(callback_data(view.token, "close"), 1, 1, 10, now=NOW)
    assert "private" not in str(error.value)


async def test_expiry_cleanup_is_bounded_and_missing_origin_fails_closed(store):
    source = await bound(store, lifetime=timedelta(seconds=1))
    child = await bound(store, message=11, parent=source.token)
    await bound(store, message=12, lifetime=timedelta(seconds=1))
    expired_at = NOW + timedelta(seconds=1)
    data = callback_data(child.token, "back")
    assert await store.purge(now=expired_at, limit=1) == 1
    with pytest.raises(NavigationUnavailable):
        await store.parent(data, 1, 1, 11, now=expired_at)
    assert await store.purge(now=NOW + timedelta(seconds=1), limit=1) == 1
    assert await store.purge(now=NOW + timedelta(seconds=1), limit=1) == 0
    assert (
        await store.resolve(callback_data(child.token, "close"), 1, 1, 11, now=NOW)
    ).name == "close"


async def test_concurrent_views_are_separate_and_tokens_never_overwrite_existing_state(
    store, monkeypatch
):
    values = await asyncio.gather(*(bound(store, message=i) for i in range(1, 11)))
    assert len({view.token for view in values}) == 10
    monkeypatch.setattr(
        "sui_bot.navigation.repository.secrets.token_urlsafe", lambda size: values[0].token
    )
    state = ViewState(route="faq.root")
    with pytest.raises(sqlite3.IntegrityError):
        await store.create(1, 1, state, now=NOW)
    original = await store.resolve(callback_data(values[0].token, "open"), 1, 1, 1, now=NOW)
    assert original.view.state.route == "catalog.list"


@pytest.mark.parametrize(
    "actor,chat,administrator", [(0, 0, False), (True, 1, False), (1, 2, False), (1, 1, "yes")]
)
async def test_owner_inputs_are_strict(store, actor, chat, administrator):
    state = ViewState(route="faq.root")
    with pytest.raises(NavigationUnavailable):
        await store.create(actor, chat, state, now=NOW, administrator=administrator)


@pytest.mark.parametrize("message_id", [0, -1, True])
async def test_message_binding_inputs_are_strict(store, message_id):
    view = await bound(store)
    with pytest.raises(NavigationUnavailable):
        await store.bind(view.token, 1, 1, message_id, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await store.resolve(callback_data(view.token, "close"), 1, 1, message_id, now=NOW)


@pytest.mark.parametrize("limit", [0, 1001, True])
async def test_cleanup_limits_are_strict(store, limit):
    with pytest.raises(ValueError):
        await store.purge(now=NOW, limit=limit)


async def test_invalid_or_unbounded_state_is_rejected(store):
    for state in (
        ViewState(route="faq.root", actions={"back": {}}),
        ViewState(route="faq.root", params={"oversized": "x" * 8192}),
        ViewState(route="faq.root", params={"nan": float("nan")}),
    ):
        with pytest.raises(ValueError):
            await store.create(1, 1, state, now=NOW)
    state = ViewState(route="faq.root")
    for lifetime in (timedelta(0), timedelta(days=31)):
        with pytest.raises(ValueError):
            await store.create(1, 1, state, now=NOW, lifetime=lifetime)
    with pytest.raises(ValueError):
        await store.create(1, 1, state, now=NOW, requires_admin="yes")
    with pytest.raises(ValidationError):
        ViewState(route="faq.root", actions={"invalid-action": {}})
