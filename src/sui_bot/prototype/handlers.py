"""Private start, referral and menu intake."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message, Update

from sui_bot.config import TelegramSettings
from sui_bot.monitoring.models import Event
from sui_bot.prototype.presenter import Presenter
from sui_bot.referrals.service import Referrals
from sui_bot.telegram.actors import private_actor


class Handlers:
    def __init__(self, presenter: Presenter, settings: TelegramSettings) -> None:
        self.presenter, self.settings = presenter, settings

    async def start(self, message: Message, event_update: Update) -> None:
        actor = private_actor(message)
        if actor is not None and self.settings.allows_customer(actor.id):
            parts = (message.text or "").split(maxsplit=1)
            if len(parts) == 2:
                await Referrals(self.presenter.copy.repository.database).accept(
                    actor.id, parts[1], datetime.now(UTC)
                )
            await self.presenter.start(message.chat.id, update_id=event_update.update_id)

    async def menu(self, message: Message, event_update: Update) -> None:
        actor = private_actor(message)
        if actor is not None and self.settings.allows_customer(actor.id):
            await self.presenter.menu(actor.id, update_id=event_update.update_id)


def router(presenter: Presenter, settings: TelegramSettings) -> Router:
    result = Router(name="private_menu")
    handlers = Handlers(presenter, settings)
    result.message.filter(F.chat.type == "private")
    result.message.register(
        handlers.start, Command("start"), flags={"monitoring_event": Event.START}
    )
    result.message.register(handlers.menu, Command("menu"), flags={"monitoring_event": Event.MENU})
    result.message.register(handlers.menu, F.text)
    return result
