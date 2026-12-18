"""One dispatcher and worker lifetime behind separate private-test and service entry points."""

import os
from contextlib import AsyncExitStack
from pathlib import Path

from aiogram import Bot
from pydantic import TypeAdapter

from sui_bot.cli import initialize, prepare
from sui_bot.config import Settings, load_settings
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.orders.access.apply import AccessWorker
from sui_bot.orders.application.service import PaidPurchase
from sui_bot.orders.application.worker import PaidPurchaseWorker
from sui_bot.payments.runtime.lifecycle import payment_runtime
from sui_bot.prototype.checkout import checkout_services
from sui_bot.prototype.composition import compose
from sui_bot.service import ownership, release
from sui_bot.storage.database import Database
from sui_bot.telegram.copy import display_timezone
from sui_bot.users.models import TelegramId


def test_identity() -> int:
    try:
        return TypeAdapter(TelegramId).validate_python(int(os.environ["SUI_BOT_TEST_BOT_ID"]))
    except KeyError, ValueError:
        raise ValueError(
            "A private test-bot identity must be configured before prototype intake"
        ) from None


async def run_prototype(config_path: Path) -> None:
    settings = load_settings(config_path)
    expected_test_bot_id = test_identity()
    if settings.telegram.expected_bot_id != expected_test_bot_id:
        raise ValueError("The interface prototype is restricted to the designated test bot")
    with ownership(settings.database, expected_test_bot_id):
        await initialize(config_path)
        await run(settings, preflight=False)


async def serve(config_path: Path) -> None:
    settings = release(load_settings(config_path), config_path)
    with ownership(settings.database, settings.telegram.expected_bot_id):
        await run(settings, preflight=True)


async def run(settings: Settings, *, preflight: bool) -> None:
    async with AsyncExitStack() as stack:
        stack.enter_context(display_timezone(settings.timezone))
        if preflight:
            if settings.panel is None:
                raise RuntimeError("Missing panel configuration")
            await prepare(settings)
        bot = await stack.enter_async_context(Bot(settings.telegram.token().get_secret_value()))
        identity = await bot.me()
        if identity.id != settings.telegram.expected_bot_id:
            raise RuntimeError("Telegram returned an unexpected bot identity")
        webhook = await bot.get_webhook_info()
        if webhook.url:
            raise RuntimeError("Existing webhook must be investigated before starting polling")
        panel = (
            await stack.enter_async_context(NativePanelClient(settings.panel))
            if settings.panel is not None
            else None
        )
        if preflight and (not identity.username or not identity.is_bot):
            raise RuntimeError("Missing service identity")
        database = Database(settings.database)
        payments = await stack.enter_async_context(payment_runtime(settings.payments, database))
        checkout = None
        if panel is not None and payments is not None:
            checkout = checkout_services(
                database, panel, payments, settings.telegram, identity.username
            )
        if panel is not None:
            existing = AccessWorker(database, panel, panel.settings.key)
            stack.push_async_callback(existing.stop)
            await existing.start()
            purchases = PaidPurchaseWorker(PaidPurchase(database, panel, panel.settings.key))
            stack.push_async_callback(purchases.stop)
            await purchases.start()
        dispatcher = compose(
            bot,
            database,
            settings.telegram,
            panel=panel,
            checkout=checkout,
            public_contacts=settings.public_contacts,
            source_trust=settings.source_trust,
        )
        await dispatcher.start_polling(
            bot,
            allowed_updates=dispatcher.resolve_used_update_types(),
            close_bot_session=False,
            handle_as_tasks=True,
            tasks_concurrency_limit=16,
        )
