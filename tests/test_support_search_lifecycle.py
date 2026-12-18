"""Search and explicit lifecycle actions through the real application dispatcher."""

from datetime import timedelta

import pytest

from sui_bot.content.models import RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.support.search import FEATURE
from tests.support.telegram_app import NOW, Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    app = await create_harness(tmp_path)
    support = SupportRepository(app.database)
    own = await support.create(
        Actor(1),
        "Own synthetic connection",
        Payload(RichText("Own message")),
        source_key="owner",
        now=NOW,
    )
    foreign = await support.create(
        Actor(100),
        "Foreign synthetic connection",
        Payload(RichText("Other message")),
        source_key="foreign",
        username="SyntheticOwner",
        now=NOW,
    )
    app.support, app.own, app.foreign = support, own.ticket_id, foreign.ticket_id
    return app


async def administrative(app):
    await app.text("/admin")
    await app.click("support")


async def own_history(app):
    await app.text("/support")
    await app.click("ticket_0")


async def query(app, text):
    await app.click("search")
    await app.text(text)


async def test_owner_search_never_returns_another_owners_ticket(app):
    await app.text("/support")
    await app.click("filter_all")
    await query(app, "100")
    view = await app.view()
    assert view.state.params["query"] == "100"
    assert "ticket_0" not in view.state.actions
    assert "пока нет" in app.card_text()


async def test_admin_search_retains_filter_and_query_through_history_and_back(app):
    await administrative(app)
    await app.click("filter_open")
    await query(app, "100")
    expected = (await app.view()).state.params
    assert expected["selected"] == "open"
    assert expected["query"] == "100"
    await app.click("ticket_0")
    assert "Other message" in app.card_text()
    await app.click("directory")
    assert (await app.view()).state.params == expected


async def test_ticket_number_search_and_clear_restore_all_directory_rows(app):
    await administrative(app)
    await query(app, f"#{app.foreign}")
    assert "ticket_0" in (await app.view()).state.actions
    assert "ticket_1" not in (await app.view()).state.actions
    await app.click("clear_search")
    assert (await app.view()).state.params["query"] is None
    assert "ticket_1" in (await app.view()).state.actions


async def test_literal_subject_search_uses_existing_case_insensitive_directory_rules(app):
    await administrative(app)
    await query(app, "FOREIGN synthetic")
    await app.click("ticket_0")
    assert "Other message" in app.card_text()


async def test_search_context_survives_dispatcher_reconstruction(app):
    await administrative(app)
    await app.click("search")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text("100")
    assert (await restarted.view()).state.params["query"] == "100"


async def test_old_search_prompt_does_not_cancel_a_newer_search(app):
    await administrative(app)
    await app.click("search")
    old, old_id = app.button_data("close"), app.session.card_id
    await administrative(app)
    await app.click("search")
    coordinator = InputCoordinator(app.database)
    coordinator.register(FEATURE)
    before = await coordinator.current(1, now=NOW)
    await app.click("close", data=old, message_id=old_id)
    assert (await coordinator.current(1, now=NOW)).id == before.id
    await app.text("100")
    assert (await app.view()).state.params["query"] == "100"


async def test_overlong_search_keeps_the_same_input_and_directory_unchanged(app):
    await administrative(app)
    await app.click("search")
    await app.text("x" * 129)
    assert "128" in app.session.calls[-1].text
    coordinator = InputCoordinator(app.database)
    coordinator.register(FEATURE)
    assert await coordinator.current(1, now=NOW) is not None
    await app.text("100")
    assert (await app.view()).state.params["query"] == "100"


async def test_close_confirmation_is_required_and_back_leaves_ticket_open(app):
    await own_history(app)
    await app.click("close_ticket")
    assert (await app.support.get(Actor(1), app.own)).status == "open"
    await app.click("back")
    assert (await app.support.get(Actor(1), app.own)).status == "open"
    assert "Own message" in app.card_text()


async def test_confirmed_close_and_reopen_keep_the_same_history_and_ticket_id(app):
    await own_history(app)
    await app.click("close_ticket")
    await app.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "closed"
    assert "reopen_ticket" in (await app.view()).state.actions
    assert "reply" not in (await app.view()).state.actions
    await app.click("reopen_ticket")
    await app.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "open"
    assert [item.body.text for item in await app.support.history(Actor(1), app.own)] == [
        "Own message"
    ]


async def test_new_public_reply_invalidates_an_older_close_confirmation(app):
    await own_history(app)
    await app.click("close_ticket")
    await app.support.reply(
        Actor(1), app.own, Payload(RichText("Newer reply")), source_key="newer", now=NOW
    )
    await app.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "open"
    assert "изменилось" in app.session.calls[-1].text
    assert "Newer reply" in app.card_text()


async def test_confirmed_action_cannot_be_applied_twice_from_the_same_callback(app):
    await own_history(app)
    await app.click("close_ticket")
    data, card = app.button_data("confirm"), app.session.card_id
    await app.click("confirm")
    closed = await app.support.get(Actor(1), app.own)
    await app.click("confirm", data=data, message_id=card)
    assert (await app.support.get(Actor(1), app.own)).revision == closed.revision


async def test_administrator_can_close_another_users_ticket_without_owner_privilege_fallback(app):
    await administrative(app)
    await query(app, "100")
    await app.click("ticket_0")
    await app.click("close_ticket")
    assert (await app.view()).requires_admin
    await app.click("confirm")
    assert (await app.support.get(Actor(1, True), app.foreign)).status == "closed"


async def test_lifecycle_confirmation_survives_dispatcher_reconstruction(app):
    await own_history(app)
    await app.click("close_ticket")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "closed"


async def test_second_owner_reopen_is_blocked_by_its_actual_cooldown(app):
    await own_history(app)
    for action in ("close_ticket", "reopen_ticket", "close_ticket"):
        await app.click(action)
        await app.click("confirm")
    await app.click("reopen_ticket")
    await app.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "closed"
    assert "Открыть обращение снова можно после" in app.session.calls[-1].text


async def test_administrator_cannot_reopen_a_second_active_ticket_for_the_owner(app):
    await own_history(app)
    await app.click("close_ticket")
    await app.click("confirm")
    await app.support.create(
        Actor(1),
        "Another active request",
        Payload(RichText("Other body")),
        source_key="another",
        now=NOW + timedelta(hours=2),
    )
    await administrative(app)
    await query(app, f"#{app.own}")
    await app.click("ticket_0")
    await app.click("reopen_ticket")
    await app.click("confirm")
    assert (await app.support.get(Actor(1), app.own)).status == "closed"
    assert "другое открытое" in app.session.calls[-1].text


async def test_search_removes_only_the_confirmed_bot_prompt_after_displaying_results(app):
    await administrative(app)
    await app.click("search")
    prompt = app.session.card_id
    incoming = app.session.counter + 1
    await app.text("100")
    deleted = [
        call.message_id for call in app.session.calls if call.__api_method__ == "deleteMessage"
    ]
    assert prompt in deleted
    assert incoming not in deleted
    assert (await app.view()).state.params["query"] == "100"


async def test_administrator_revocation_prevents_an_existing_foreign_ticket_confirmation(app):
    await administrative(app)
    await query(app, "100")
    await app.click("ticket_0")
    await app.click("close_ticket")
    original = app.button_data("confirm")
    object.__setattr__(app.settings, "administrators", (900,))
    await app.click("confirm", data=original)
    assert (await app.support.get(Actor(100), app.foreign)).status == "open"


async def test_search_explicit_cancel_finishes_only_its_current_input(app):
    await administrative(app)
    await app.click("search")
    await app.click("close")
    coordinator = InputCoordinator(app.database)
    coordinator.register(FEATURE)
    assert await coordinator.current(1, now=NOW) is None


async def test_catalogue_distinguishes_owner_search_from_staff_search(app, monkeypatch):
    from pathlib import Path

    from aiogram.types import Message

    from tests.support.telegram_app import OWNER

    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from catalog_roles import message_role

    incoming = Message(
        message_id=75,
        date=NOW,
        chat={"id": OWNER.id, "type": "private"},
        from_user=OWNER,
        text="x" * 129,
    )
    await app.text("/support")
    await app.click("filter_all")
    await app.click("search")
    assert not await message_role(app.database, incoming)
    await app.text(incoming.text)
    await app.click("close")
    await administrative(app)
    await app.click("search")
    assert await message_role(app.database, incoming)
