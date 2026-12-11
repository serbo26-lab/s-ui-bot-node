"""Compose and start only the dedicated test interface."""

from pathlib import Path

from aiogram import Bot, Dispatcher

from sui_bot.cli import initialize
from sui_bot.config import load_settings
from sui_bot.content.repository import ContentRepository
from sui_bot.prototype.copy import Copy
from sui_bot.prototype.handlers import router
from sui_bot.prototype.presenter import Presenter
from sui_bot.storage.database import Database

TEST_BOT_ID = 8770568864


async def run_prototype(config_path: Path) -> None:
    settings = load_settings(config_path)
    if settings.telegram.expected_bot_id != TEST_BOT_ID:
        raise ValueError("The interface prototype is restricted to the designated test bot")
    await initialize(config_path)
    async with Bot(settings.telegram.token().get_secret_value()) as bot:
        identity = await bot.get_me()
        if identity.id != TEST_BOT_ID:
            raise RuntimeError("Telegram returned an unexpected bot identity")
        webhook = await bot.get_webhook_info()
        if webhook.url:
            raise RuntimeError("Existing webhook must be investigated before starting polling")
        copy = Copy(ContentRepository(Database(settings.database)))
        dispatcher = Dispatcher()
        dispatcher.include_router(router(Presenter(bot, copy), settings.telegram))
        await dispatcher.start_polling(bot, allowed_updates=dispatcher.resolve_used_update_types())
