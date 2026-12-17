"""One actual Telegram actor is observed before private handlers read the registry."""

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.types import CallbackQuery, Chat, InaccessibleMessage, Message, User

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.composition import compose
from sui_bot.telegram.actors import private_actor
from sui_bot.telegram.customers import CustomerMiddleware, utc_now
from sui_bot.users.repository import CustomerRepository
from tests.support.telegram_app import NOW, OWNER

BOT = User(id=123456789, is_bot=True, first_name="Bot")


def message(actor=OWNER, *, chat_id=1, chat_type="private"):
    return Message(
        message_id=1, date=NOW, chat=Chat(id=chat_id, type=chat_type), from_user=actor, text="test"
    )


def callback(actor=OWNER, *, source=None):
    return CallbackQuery(
        id="test",
        from_user=actor,
        chat_instance="test",
        data="unused",
        message=source if source is not None else message(BOT),
    )


@pytest.mark.parametrize(
    "event",
    [
        message(actor=None),
        message(BOT),
        message(chat_id=2),
        message(chat_id=-1, chat_type="group"),
        callback(BOT),
        callback(source=message(BOT, chat_id=2)),
        CallbackQuery(
            id="inline", from_user=OWNER, chat_instance="test", inline_message_id="inline"
        ),
        callback(source=InaccessibleMessage(chat=Chat(id=1, type="private"), message_id=1, date=0)),
        Chat(id=1, type="private"),
    ],
)
def test_private_actor_rejects_non_private_and_inaccessible_sources(event):
    assert private_actor(event) is None


async def test_identity_is_committed_before_handler_with_one_stable_reference(admin):
    customers = CustomerRepository(admin.database)
    middleware = CustomerMiddleware(
        customers, lambda identifier: identifier == 1, clock=lambda: NOW
    )
    values = {}

    async def handler(event, data):
        assert await customers.get(1) == data["customer"]
        assert data["customer"].telegram_id == 1
        return "handled"

    assert await middleware(handler, message(), values) == "handled"
    assert values["customer"].first_seen_at == NOW
    original_reference = values["customer"].reference
    await middleware(handler, callback(), values)
    assert values["customer"].reference == original_reference
    assert await customers.get(BOT.id) is None
    assert (await customers.directory()).total == 1


async def test_denied_or_foreign_sources_reach_handlers_without_registering_identity(admin):
    customers = CustomerRepository(admin.database)
    middleware = CustomerMiddleware(customers, lambda identifier: False)
    handler = AsyncMock(return_value="handled")
    for event in (message(), callback(), message(chat_id=2)):
        values = {"existing": "unchanged"}
        assert await middleware(handler, event, values) == "handled"
        assert values == {"existing": "unchanged"}
    assert handler.await_count == 3
    assert (await customers.directory()).total == 0


async def test_callback_identity_updates_real_user_not_the_bot_message_author(admin):
    customers = CustomerRepository(admin.database)
    moments = iter([NOW, NOW + timedelta(seconds=1), NOW + timedelta(seconds=2)])
    middleware = CustomerMiddleware(customers, lambda identifier: True, clock=lambda: next(moments))
    handler = AsyncMock()
    initial = OWNER.model_copy(update={"username": "Before", "last_name": "Old"})
    changed = OWNER.model_copy(update={"username": "After", "first_name": "New", "last_name": None})
    await middleware(handler, message(initial), {})
    await middleware(handler, callback(changed), {})
    current = await customers.get(1)
    assert current.username == "After"
    assert current.first_name == "New"
    assert current.last_name is None
    assert (await customers.directory(query="Before")).total == 0
    assert (await customers.directory(query="@after")).total == 1
    removed = changed.model_copy(update={"username": None})
    await middleware(handler, callback(removed), {})
    assert (await customers.get(1)).username is None
    assert (await customers.directory(query="After")).total == 0
    assert await customers.get(BOT.id) is None


async def test_concurrent_first_updates_do_not_duplicate_customer_and_old_identity_cannot_win(
    admin,
):
    customers = CustomerRepository(admin.database)

    def allowed(identifier):
        return True

    initial = CustomerMiddleware(customers, allowed, clock=lambda: NOW)
    later = CustomerMiddleware(customers, allowed, clock=lambda: NOW + timedelta(seconds=1))
    handler = AsyncMock()
    old = message(OWNER.model_copy(update={"username": "Before"}))
    new = callback(OWNER.model_copy(update={"username": "After"}))
    await asyncio.gather(initial(handler, old, {}), later(handler, new, {}))
    assert (await customers.directory()).total == 1
    assert (await customers.get(1)).username == "After"
    await initial(handler, old, {})
    assert (await customers.get(1)).username == "After"


async def test_assembled_application_observes_start_and_callback_and_survives_restart(admin):
    initial = OWNER.model_copy(update={"username": "Before", "language_code": "ru"})
    await admin.text("/start", actor=initial)
    customers = CustomerRepository(admin.database)
    before = await customers.get(1)
    assert before.username == "Before"
    await admin.text("/admin", actor=initial)
    await admin.click("interface", actor=initial)
    view = await admin.view()
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    changed = OWNER.model_copy(update={"username": "After", "language_code": "en"})
    await admin.click("faq", data=callback_data(view.token, "faq"), actor=changed)
    current = await customers.get(1)
    assert current.reference == before.reference
    assert current.first_seen_at == before.first_seen_at
    assert current.username == "After"
    assert current.language_code == "en"
    assert (await admin.view()).state.route == "admin.faq"
    assert await customers.get(BOT.id) is None


async def test_forged_private_chat_cannot_invoke_start_or_register_a_customer(admin):
    await admin.feed(message=message(OWNER, chat_id=2).model_copy(update={"text": "/start"}))
    assert (await CustomerRepository(admin.database).directory()).total == 0
    assert admin.session.calls == []


async def test_middleware_is_a_separate_role_policy_from_the_callback_destination(admin):
    nav = NavigationRepository(admin.database)
    view = await nav.create(1, 1, ViewState(route="unknown"), now=NOW)
    await nav.bind(view.token, 1, 1, 1000, now=NOW)
    await admin.click("close", data=callback_data(view.token, "close"), message_id=1000)
    assert (await CustomerRepository(admin.database).get(1)).telegram_id == 1
    assert admin.session.calls[-1].show_alert is True


def test_default_observation_time_is_explicit_utc():
    assert utc_now().utcoffset() == timedelta(0)
