"""Test-only routing with explicit actor and chat authorization."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, WidgetQuery

from sui_bot.config import TelegramSettings
from sui_bot.prototype.presenter import MENU, Presenter

CALLBACK_PREFIX = "demo:"


class Handlers:
    def __init__(self, presenter: Presenter, settings: TelegramSettings) -> None:
        self.presenter, self.settings = presenter, settings

    async def start(self, message: Message) -> None:
        if message.from_user and self.settings.is_administrator(message.from_user.id):
            await self.presenter.start(message.chat.id)

    async def menu(self, message: Message) -> None:
        if not message.from_user or not self.settings.is_administrator(message.from_user.id):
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
            "admin",
        ]
        action = dict(zip(labels, actions, strict=True)).get(message.text or "", "menu")
        await self.action(message.chat.id, action)

    async def action(self, chat_id: int, action: str) -> None:
        if action == "menu":
            await self.presenter.start(chat_id)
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
        elif action in {"faq", "support"}:
            await self.presenter.rich(chat_id, action)
        elif action == "faq:subscription":
            await self.presenter.rich(chat_id, "faq", "subscription")
        elif action in {"trial", "profile", "proxy", "admin"}:
            await self.presenter.simple(chat_id, "demo." + action)

    async def callback(self, query: CallbackQuery) -> None:
        if (
            not self.settings.is_administrator(query.from_user.id)
            or not isinstance(query.message, Message)
            or query.message.chat.id != query.from_user.id
        ):
            await query.answer()
            return
        await query.answer()
        action = (query.data or "").removeprefix(CALLBACK_PREFIX)
        if action == "close":
            await self.presenter.close(query.message.chat.id, query.message.message_id)
        else:
            await self.action(query.message.chat.id, action.removeprefix("invoice:"))

    async def widget(self, query: WidgetQuery) -> None:
        if (
            not self.settings.is_administrator(query.from_user.id)
            or not query.chat
            or query.chat.id != query.from_user.id
        ):
            await self.presenter.bot.answer_widget_query(query.id)
            return
        await self.presenter.bot.answer_widget_query(query.id)
        await self.action(
            query.chat.id, query.data.removeprefix(CALLBACK_PREFIX).removeprefix("invoice:")
        )


def router(presenter: Presenter, settings: TelegramSettings) -> Router:
    result = Router(name="interface_prototype")
    handlers = Handlers(presenter, settings)
    result.message.filter(F.chat.type == "private")
    result.message.register(handlers.start, Command("start", "menu"))
    result.message.register(handlers.menu, F.text)
    result.callback_query.register(handlers.callback, F.data.startswith(CALLBACK_PREFIX))
    result.widget_query.register(handlers.widget, F.data.startswith(CALLBACK_PREFIX))
    return result
