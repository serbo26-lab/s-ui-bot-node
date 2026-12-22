"""Retire only current private payment cards for a locally closed order."""

import asyncio
from contextlib import suppress
from datetime import UTC, datetime

from aiogram.exceptions import TelegramAPIError

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.payments.reading.history import Record
from sui_bot.telegram.accounts.history import ENTRY
from sui_bot.telegram.catalog.checkout_views import PAYMENT
from sui_bot.telegram.screens import ScreenPublisher


async def retire_invoice_cards(publisher: ScreenPublisher, item: Record) -> None:
    owner = item.owner
    async with publisher.navigation.database.connect() as conn:
        cards = await conn.execute_fetchall(
            "SELECT v.token,n.message_id FROM navigation_messages n "
            "JOIN navigation_views v ON v.token=n.active_token "
            "WHERE n.actor_id=? AND n.chat_id=? AND v.requires_admin=0 "
            "AND json_extract(v.state_json,'$.route') IN (?,?) "
            "AND json_extract(v.state_json,'$.params.order_id')=?",
            (owner, owner, PAYMENT, ENTRY, item.value.order.id),
        )
    # The financial transaction has committed. Telegram cleanup is best effort.
    with suppress(TimeoutError):
        async with asyncio.timeout(5):
            for token, message in cards:
                with suppress(NavigationUnavailable, TelegramAPIError):
                    await publisher.close(
                        callback_data(token, "close"),
                        owner,
                        message,
                        now=datetime.now(UTC),
                        administrator=False,
                    )
