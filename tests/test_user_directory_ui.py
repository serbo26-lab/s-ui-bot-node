"""Composed known-user browsing, exact search and shared-profile return paths."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.types import User

from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.profiles.views import PROFILE
from sui_bot.telegram.users.params import DIRECTORY, SEARCH
from sui_bot.users.directory import AccessUnavailable
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    result = await create_harness(tmp_path)
    for identifier in range(2, 27):
        await CustomerRepository(result.database).observe(
            TelegramIdentity(
                telegram_id=identifier,
                username=f"Example{identifier}" if identifier < 26 else None,
                first_name="Example",
            ),
            datetime.now(UTC) - timedelta(seconds=identifier),
        )
    return result


async def directory(app):
    await app.text("/admin")
    await app.click("users")
    assert (await app.view()).state.route == DIRECTORY


async def all_users(app):
    await directory(app)
    await app.click("mode_all")


def identifiers(view):
    return [
        value["telegram_id"] for key, value in view.state.actions.items() if key.startswith("user_")
    ]


async def test_default_active_source_failure_is_explicit_and_all_known_remains_available(app):
    await directory(app)
    assert (await app.view()).state.params["mode"] == "active"
    assert "не удалось проверить" in app.card_text()
    assert "Найдено: 0" not in app.card_text()
    assert not identifiers(await app.view())
    await app.click("mode_all")
    assert "Найдено: 26" in app.card_text()
    assert identifiers(await app.view()) == list(range(1, 11))
    assert len(identifiers(await app.view())) == 10


async def test_next_previous_first_and_profile_return_keep_exact_page_without_a_cursor_stack(app):
    await all_users(app)
    card = app.session.card_id
    await app.click("next")
    second = await app.view()
    assert identifiers(second) == list(range(11, 21))
    assert second.state.params["page"] == 2
    assert len(second.state.params["previous"]) == 24
    await app.click("next")
    assert identifiers(await app.view()) == list(range(21, 27))
    await app.click("previous")
    assert (await app.view()).state.params == second.state.params
    await app.click("user_3")
    assert (await app.view()).state.route == PROFILE
    assert (await app.view()).state.params["telegram_id"] == 14
    await app.click("back")
    assert (await app.view()).state.params == second.state.params
    assert app.session.card_id == card
    await app.click("first")
    assert (await app.view()).state.params["page"] == 1
    assert (await app.view()).state.params["previous"] is None
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


@pytest.mark.parametrize("query", ["14", "@eXaMpLe14", "EXAMPLE14"])
async def test_exact_search_is_all_known_and_returns_from_profile_to_the_same_results(app, query):
    await directory(app)
    await app.click("search")
    assert (await app.view()).state.route == SEARCH
    await app.text(query)
    result = await app.view()
    assert result.state.route == DIRECTORY
    assert result.state.params["mode"] == "all"
    assert result.state.params["query"] == query
    assert identifiers(result) == [14]
    assert await InputCoordinator(app.database).current(1, now=datetime.now(UTC)) is None
    await app.click("user_0")
    await app.click("back")
    assert (await app.view()).state.params == result.state.params
    await app.click("clear_search")
    assert (await app.view()).state.params["query"] is None
    assert "Найдено: 26" in app.card_text()


async def test_search_cancel_restores_the_original_mode_and_second_page(app):
    await all_users(app)
    await app.click("next")
    before = await app.view()
    await app.click("search")
    await app.click("back")
    assert (await app.view()).state.params == before.state.params
    assert await InputCoordinator(app.database).current(1, now=datetime.now(UTC)) is None


async def test_ambiguous_username_lists_every_match_and_never_opens_the_first_implicitly(app):
    users = CustomerRepository(app.database)
    for identifier in range(100, 113):
        await users.observe(
            TelegramIdentity(telegram_id=identifier, username="SharedName", first_name="Example"),
            datetime.now(UTC),
        )
    await directory(app)
    await app.click("search")
    await app.text("@sHaReDnAmE")
    assert "Найдено: 13" in app.card_text()
    assert "Проверьте Telegram ID" in app.card_text()
    assert len(identifiers(await app.view())) == 10
    await app.click("next")
    assert len(identifiers(await app.view())) == 3
    target = identifiers(await app.view())[1]
    await app.click("user_1")
    assert (await app.view()).state.params["telegram_id"] == target


@pytest.mark.parametrize("query", ["0", "two words", "@missing"])
async def test_invalid_queries_keep_prompt_while_unknown_username_is_a_real_empty_result(
    app, query
):
    await directory(app)
    await app.click("search")
    await app.text(query)
    result = await app.view()
    if query == "@missing":
        assert result.state.route == DIRECTORY
        assert "Найдено: 0" in app.card_text()
    else:
        assert result.state.route == SEARCH
        assert "Введите Telegram ID" in app.card_text()


async def test_search_and_profile_context_survive_recomposition_restart(app):
    await all_users(app)
    await app.click("search")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text("14")
    expected = await restarted.view()
    await restarted.click("user_0")
    again = Harness(app.bot, app.database, app.settings, app.session)
    again.updates = restarted.updates
    await again.click("back")
    assert (await again.view()).state.params == expected.state.params


async def test_profile_refresh_observes_renamed_and_removed_username_with_fixed_id(app):
    await all_users(app)
    await app.click("user_1")
    users = CustomerRepository(app.database)
    for username in ("NewName", None):
        await users.observe(
            TelegramIdentity(telegram_id=2, username=username, first_name="Example"),
            datetime.now(UTC),
        )
        await app.click("refresh")
        assert (await app.view()).state.params["telegram_id"] == 2
        if username is not None:
            assert "@NewName" in app.card_text()
        else:
            assert "@NewName" not in app.card_text()


async def test_unknown_numeric_search_does_not_create_a_user(app):
    await directory(app)
    await app.click("search")
    await app.text("999999")
    assert not identifiers(await app.view())
    assert await CustomerRepository(app.database).get(999999) is None


async def test_complete_active_observation_renders_only_eligible_known_users_and_refresh_recovers(
    app,
):
    with patch(
        "sui_bot.users.directory.UserDirectory._active", AsyncMock(return_value={2, 3, 1000})
    ):
        await directory(app)
        assert identifiers(await app.view()) == [2, 3]
        assert "Найдено: 2" in app.card_text()
    with patch(
        "sui_bot.users.directory.UserDirectory._active", AsyncMock(side_effect=AccessUnavailable())
    ):
        await app.click("refresh")
        assert "не удалось проверить" in app.card_text()
        assert "Найдено: 0" not in app.card_text()
    with patch("sui_bot.users.directory.UserDirectory._active", AsyncMock(return_value={3})):
        await app.click("refresh")
        assert identifiers(await app.view()) == [3]


async def test_nonadministrator_or_revoked_admin_cannot_search_or_open_profile(app):
    await all_users(app)
    before = await app.view()
    await app.click("user_0", actor=User(id=88, is_bot=False, first_name="Other"))
    assert (await app.view()).token == before.token
    denied = Harness(
        app.bot, app.database, app.settings.model_copy(update={"administrators": ()}), app.session
    )
    denied.updates = app.updates
    await denied.click("search")
    assert (await app.view()).token == before.token


async def test_old_page_buttons_cannot_open_another_user_or_apply_to_a_new_search(app):
    await all_users(app)
    old = app.button_data("user_0")
    await app.click("search")
    await app.text("14")
    before = await app.view()
    await app.click("user_0", data=old)
    assert (await app.view()).token == before.token
    assert (await app.view()).state.route == DIRECTORY


async def test_search_presentation_failure_can_be_left_without_trapping_future_admin_actions(app):
    await all_users(app)
    await app.click("search")
    normal = app.session.make_request

    async def transport(bot, method, timeout=None):
        if method.__api_method__ == "editMessageText":
            raise TelegramNetworkError(method=method, message="Synthetic screen failure")
        return await normal(bot, method, timeout)

    with patch.object(app.session, "make_request", transport), pytest.raises(TelegramNetworkError):
        await app.text("14")
    await app.text("/admin")
    await app.click("users")
    await app.click("search")
    await app.text("15")
    assert identifiers(await app.view()) == [15]


async def test_open_customer_directly_from_profile_cancel_without_delivery(app):
    await all_users(app)
    await app.click("user_1")
    original = await app.view()
    assert original.state.params["telegram_id"] == 2
    await app.click("direct_message")
    await app.text("Example review")
    assert "confirm" in (await app.view()).state.actions
    assert "Example2" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.params == original.state.params
    assert (await app.view()).state.route == PROFILE
