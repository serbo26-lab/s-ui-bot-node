"""Only incoming actions are restricted; paid evidence is never discarded."""

from datetime import UTC, datetime
from sqlite3 import OperationalError
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import CallbackQuery, Chat, Message, SuccessfulPayment, User

from sui_bot.content.models import RichText
from sui_bot.telegram.restrictions.guard import RestrictionGuard

NOW = datetime(2033, 5, 6, tzinfo=UTC)
USER = User(id=2, is_bot=False, first_name="Example")


def message(**fields):
    return Message(
        message_id=7, date=NOW, chat=Chat(id=2, type="private"), from_user=USER, **fields
    )


@pytest.fixture
def guard():
    restrictions = SimpleNamespace(read=AsyncMock(return_value=SimpleNamespace(blocked=True)))
    content = SimpleNamespace(get=AsyncMock(return_value=RichText("SQL notice")))
    bot = SimpleNamespace(send_message=AsyncMock(), answer_callback_query=AsyncMock())
    return RestrictionGuard(restrictions, content, bot)


async def test_successful_payment_is_forwarded_without_even_reading_customer_restriction(guard):
    paid = message(
        successful_payment=SuccessfulPayment(
            currency="RUB",
            total_amount=100,
            invoice_payload="invented-order",
            telegram_payment_charge_id="invented-telegram-reference",
            provider_payment_charge_id="invented-provider-reference",
        )
    )
    handler = AsyncMock(return_value="handled")
    assert await guard(handler, paid, {}) == "handled"
    guard.restrictions.read.assert_not_awaited()
    handler.assert_awaited_once_with(paid, {})


async def test_blocked_callback_is_acknowledged_but_does_not_reach_customer_action(guard):
    event = CallbackQuery(
        id="invented", from_user=USER, message=message(), data="invented", chat_instance="invented"
    )
    handler = AsyncMock()
    await guard(handler, event, {})
    handler.assert_not_awaited()
    guard.bot.answer_callback_query.assert_awaited_once_with(
        "invented", "SQL notice", show_alert=True
    )


async def test_unblocked_customer_reaches_existing_handler(guard):
    guard.restrictions.read.return_value = SimpleNamespace(blocked=False)
    handler = AsyncMock(return_value="forwarded")
    event = message(text="/start")
    assert await guard(handler, event, {}) == "forwarded"
    handler.assert_awaited_once_with(event, {})
    guard.bot.send_message.assert_not_awaited()


async def test_failed_restriction_read_does_not_fabricate_permission(guard):
    guard.restrictions.read.side_effect = OperationalError("Database unavailable")
    handler = AsyncMock()
    event = message(text="/start")
    with pytest.raises(OperationalError):
        await guard(handler, event, {})
    handler.assert_not_awaited()
