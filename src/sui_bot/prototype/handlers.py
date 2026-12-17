"""Private start and menu intake. Standalone card fixtures are opt-in only."""

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, Update

from sui_bot.config import TelegramSettings
from sui_bot.monitoring.models import Event
from sui_bot.prototype.presenter import MENU, Presenter
from sui_bot.referrals.service import Referrals
from sui_bot.telegram.actors import private_actor

CALLBACK_PREFIX = "demo:"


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
        if actor is None or not self.settings.allows_customer(actor.id):
            return
        labels = await self.presenter.copy.values(*(f"menu.{key}" for key in MENU), "menu.admin")
        actions = [
            "trial",
            "catalog",
            "subscription",
            "profile",
            "support",
            "faq",
            "proxy",
            "information",
            "admin",
        ]
        action = dict(zip(labels, actions, strict=True)).get(message.text or "", "menu")
        await self.action(message.chat.id, action, update_id=event_update.update_id)

    async def action(self, chat_id: int, action: str, *, update_id: int | None = None) -> None:
        if action == "admin" and not self.settings.is_administrator(chat_id):
            return
        if action == "menu":
            await self.presenter.menu(chat_id, update_id=update_id)
        elif action in {"catalog", "subscription", "month", "year"}:
            await self.presenter.card(chat_id, action)
        elif action.startswith("text:") and action[5:] in {
            "catalog",
            "subscription",
            "month",
            "year",
        }:
            await self.presenter.card(chat_id, action[5:], text_only=True)
        elif action == "links":
            await self.presenter.links(chat_id)
        elif action == "faq":
            await self.presenter.rich(chat_id, action)
        elif action == "faq:subscription":
            await self.presenter.rich(chat_id, "faq", "subscription")
        elif action in {"profile", "admin"}:
            await self.presenter.simple(chat_id, "demo." + action)

    async def callback(self, query: CallbackQuery, event_update: Update) -> None:
        actor = private_actor(query)
        if (
            actor is None
            or not self.settings.allows_customer(actor.id)
            or not isinstance(query.message, Message)
        ):
            await query.answer()
            return
        await query.answer()
        action = (query.data or "").removeprefix(CALLBACK_PREFIX)
        if action == "close":
            await self.presenter.close(query.message.chat.id, query.message.message_id)
        else:
            await self.action(
                query.message.chat.id,
                action.removeprefix("invoice:"),
                update_id=event_update.update_id,
            )


def router(presenter: Presenter, settings: TelegramSettings, *, fixtures: bool = False) -> Router:
    result = Router(name="interface_prototype")
    handlers = Handlers(presenter, settings)
    result.message.filter(F.chat.type == "private")
    result.message.register(
        handlers.start, Command("start"), flags={"monitoring_event": Event.START}
    )
    result.message.register(handlers.menu, Command("menu"), flags={"monitoring_event": Event.MENU})
    if fixtures:
        result.message.register(handlers.menu, F.text)
        result.callback_query.register(handlers.callback, F.data.startswith(CALLBACK_PREFIX))
    else:

        async def unknown(message: Message, event_update: Update) -> None:
            actor = private_actor(message)
            if actor and settings.allows_customer(actor.id):
                await presenter.menu(actor.id, update_id=event_update.update_id)

        result.message.register(unknown, F.text)
    return result
