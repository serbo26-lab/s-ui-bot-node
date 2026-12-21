"""Real composed profile, current identities, typed owner scope and durable Back flows."""

from contextlib import nullcontext
from datetime import timedelta

import pytest
from aiogram.types import User

from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.callbacks import callback_data
from sui_bot.support.models import Actor, Payload, TicketUnavailable
from sui_bot.telegram.profiles.views import PROFILE
from sui_bot.telegram.support.params import ADMIN_DIRECTORY, ADMIN_HISTORY
from sui_bot.users.repository import CustomerRepository
from tests.support.history_fallback import unsupported_card
from tests.support.telegram_app import Harness
from tests.test_customers import identity
from tests.test_support_browser import NOW, open_administrative
from tests.test_support_browser import browser as browser
from tests.test_support_display_modes import settle


async def enter(app):
    await open_administrative(app)
    await app.click("ticket_0")


@pytest.mark.parametrize("ordinary", [False, True])
@pytest.mark.parametrize("closed", [False, True])
async def test_profile_returns_to_the_exact_history_and_directory_after_restart(
    browser, ordinary, closed
):
    app, support, receipt = browser
    if closed:
        ticket = await support.get(Actor(1, True), receipt.ticket_id)
        await support.close(Actor(1, True), ticket.id, expected_revision=ticket.revision, now=NOW)
    await open_administrative(app)
    await app.click("filter_closed" if closed else "filter_open")
    directory = (await app.view()).state.params
    with unsupported_card() if ordinary else nullcontext():
        await app.click("ticket_0")
        await settle(app)
    assert not {"ordinary", "native"} & (await app.view()).state.actions.keys()
    expected = await app.view()
    await app.click("profile")
    profile = await app.view()
    assert profile.state.route == PROFILE
    assert profile.state.params["telegram_id"] == 100
    assert profile.parent_token == expected.token
    assert profile.message_id == expected.message_id
    assert "Telegram ID: 100" in app.card_text()
    assert "нет данных" in app.card_text()
    assert "Заказов: 0, исполнено: 0" in app.card_text()
    assert "Всего: 0, зачтено: 0" in app.card_text()
    assert await CustomerRepository(app.database).get(100) is None
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("refresh")
    assert (await restarted.view()).parent_token == expected.token
    await restarted.click("back")
    await settle(restarted)
    returned = await restarted.view()
    assert returned.state.route == ADMIN_HISTORY
    assert returned.state.params == expected.state.params
    assert returned.requires_admin
    await restarted.click("directory")
    assert (await restarted.view()).state.params == directory


async def test_profile_rereads_username_removal_and_does_not_change_the_target(browser):
    app, _, _ = browser
    registry = CustomerRepository(app.database)
    await registry.observe(identity(username="Current_Name"), NOW)
    await enter(app)
    await app.click("profile")
    assert "@Current_Name" in app.card_text()
    await registry.observe(identity(username="Renamed"), NOW + timedelta(seconds=1))
    await app.click("refresh")
    assert "@Renamed" in app.card_text()
    assert "@Current_Name" not in app.card_text()
    await registry.observe(identity(username=None), NOW + timedelta(seconds=2))
    await app.click("refresh")
    assert "@Renamed" not in app.card_text()
    assert (await app.view()).state.params["telegram_id"] == 100
    method = app.session.contents[app.session.card_id]
    assert any(entity.url == "tg://user?id=100" for entity in method.entities or ())


async def test_sql_profile_copy_keeps_native_entities_and_treats_names_as_literal_text(browser):
    app, _, _ = browser
    await CustomerRepository(app.database).observe(
        identity().model_copy(update={"first_name": "<b>Synthetic 👩‍💻</b>"}), NOW
    )
    content = ContentRepository(app.database)
    await content.update("admin.profile.title", RichText("Synthetic customer card"), 1)
    await enter(app)
    await app.click("profile")
    assert "Synthetic customer card" in app.card_text()
    assert "<b>Synthetic 👩‍💻</b>" in app.card_text()
    method = app.session.contents[app.session.card_id]
    assert method.parse_mode is None
    start = utf16_length(method.text[: method.text.index("<b>Synthetic")])
    assert not any(
        entity.type == "bold" and entity.offset <= start < entity.offset + entity.length
        for entity in method.entities or ()
    )


async def test_owner_view_has_no_profile_even_when_owner_is_an_administrator(browser):
    app, support, _ = browser
    await support.create(
        Actor(1), "Own question", Payload(RichText("Own body")), source_key="profile-own", now=NOW
    )
    await app.text("/support")
    await app.click("ticket_0")
    owner_view = await app.view()
    assert "profile" not in owner_view.state.actions
    assert not owner_view.requires_admin
    before = len(app.session.calls)
    await app.click("profile", data=callback_data(owner_view.token, "profile"))
    assert not any(call.__api_method__.startswith("edit") for call in app.session.calls[before:])
    assert (await app.view()).token == owner_view.token


async def test_profile_is_admin_only_and_role_loss_prevents_refresh(browser):
    app, _, _ = browser
    await enter(app)
    await app.click("profile")
    data = app.button_data("refresh")
    before = len(app.session.calls)
    stranger = User(id=700, is_bot=False, first_name="Other")
    await app.click("refresh", data=data, actor=stranger)
    assert not any(call.__api_method__.startswith("edit") for call in app.session.calls[before:])
    denied = Harness(
        app.bot, app.database, app.settings.model_copy(update={"administrators": ()}), app.session
    )
    denied.updates = app.updates
    before = len(app.session.calls)
    await denied.click("refresh", data=data)
    assert not any(call.__api_method__.startswith("edit") for call in app.session.calls[before:])


async def test_profile_ticket_list_uses_an_owner_filter_not_an_ambiguous_numeric_search(browser):
    app, support, receipt = browser
    own = await support.create(
        Actor(1), "Own question", Payload(RichText("Own body")), source_key="scope-own", now=NOW
    )
    assert receipt.ticket_id == 1
    matching = await support.directory(Actor(1, True), owner_id=1)
    assert [item.ticket.id for item in matching.tickets] == [own.ticket_id]
    outsider = Actor(700)
    with pytest.raises(TicketUnavailable):
        await support.directory(outsider, owner_id=1)
    await enter(app)
    await app.click("profile")
    target = (await app.view()).state.params["telegram_id"]
    await app.click("tickets")
    view = await app.view()
    assert view.state.route == ADMIN_DIRECTORY
    assert view.state.params["owner_id"] == target
    assert "Клиент " + str(target) in app.card_text()
    await app.click("filter_closed")
    assert (await app.view()).state.params["owner_id"] == target
    method = app.session.contents[app.session.card_id]
    assert any(entity.url == "tg://user?id=" + str(target) for entity in method.entities or ())
    await app.click("filter_all")
    await app.click("search")
    assert "только среди обращений этого пользователя" in app.card_text()
    await app.text("question")
    assert (await app.view()).state.params["owner_id"] == target
    await app.click("clear_search")
    assert (await app.view()).state.params["owner_id"] == target
    # Each changed list retains its prior source. Navigate to the originating profile.
    for _ in range(8):
        if (await app.view()).state.route == PROFILE:
            break
        await app.click("back")
    assert (await app.view()).state.route == PROFILE
    assert (await app.view()).state.params["telegram_id"] == target


async def test_profile_preserves_the_older_page_position(browser):
    app, support, receipt = browser
    for index in range(15):
        await support.reply(
            Actor(1, True),
            receipt.ticket_id,
            Payload(RichText("Answer " + str(index))),
            source_key="profile-page-" + str(index),
            now=NOW + timedelta(seconds=index + 1),
        )
    await enter(app)
    await app.click("older")
    expected = (await app.view()).state.params
    assert expected["before"] is not None
    await app.click("profile")
    await app.click("back")
    assert (await app.view()).state.params == expected


async def test_profile_target_comes_from_the_actual_ticket_not_action_parameters(browser):
    app, _, _ = browser
    await enter(app)
    view = await app.view()
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE navigation_views SET state_json=json_set(state_json,"
            "'$.actions.profile',json(?)) WHERE token=?",
            ('{"telegram_id":200}', view.token),
        )
    await app.click("profile")
    assert (await app.view()).state.params["telegram_id"] == 100


async def test_profile_close_does_not_change_customer_support_or_access_state(browser):
    app, support, receipt = browser
    ticket = await support.get(Actor(1, True), receipt.ticket_id)
    await enter(app)
    await app.click("profile")
    view = await app.view()
    await app.click("close")
    assert await support.get(Actor(1, True), receipt.ticket_id) == ticket
    assert await CustomerRepository(app.database).get(100) is None
    assert any(
        call.__api_method__ == "deleteMessage" and call.message_id == view.message_id
        for call in app.session.calls
    )
