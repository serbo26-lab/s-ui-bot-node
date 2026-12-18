"""Present the shared SQL welcome and current customer menu."""

import logging
from collections.abc import Callable

from aiogram import Bot
from aiogram.types import (
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)

from sui_bot.content.models import RichText
from sui_bot.features.models import MENU_FEATURES
from sui_bot.features.repository import FeatureRepository
from sui_bot.prototype.copy import Copy
from sui_bot.telegram.content import send_text
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from sui_bot.telegram.menu.receipts.models import Reason
from sui_bot.telegram.menu.refresh import MenuRefresh
from sui_bot.telegram.templates import bot_template

MENU = tuple(item.value for item in MENU_FEATURES)
MENU_PROMPT = "menu.prompt"


class Presenter:
    def __init__(
        self,
        bot: Bot,
        copy: Copy,
        keyboard: MenuKeyboard | None = None,
        *,
        administrator: Callable[[int], bool] | None = None,
        refresh: MenuRefresh | None = None,
    ) -> None:
        self.bot, self.copy = bot, copy
        self.refresh = refresh
        self.menu_keyboard = keyboard or MenuKeyboard(
            copy.repository,
            FeatureRepository(copy.repository.database),
            administrator or (lambda _: False),
        )

    async def keyboard(self, actor_id: int) -> ReplyKeyboardMarkup | ReplyKeyboardRemove:
        return await self.menu_keyboard.build(actor_id)

    async def menu(self, chat_id: int, *, update_id: int | None = None) -> None:
        markup = await self.keyboard(chat_id)
        await self._menu_text(
            chat_id,
            await self.copy.repository.get(self.prompt_key(markup)),
            markup,
            update_id,
        )

    async def start(self, chat_id: int, *, update_id: int | None = None) -> None:
        markup = await self.keyboard(chat_id)
        prompt = self.prompt_key(markup)
        welcome = await self.copy.repository.get("welcome")
        try:
            welcome = await bot_template(self.bot, welcome)
        except ValueError:
            logging.getLogger(__name__).warning("welcome_template_unavailable")
            welcome = await self.copy.repository.get(prompt)
        if not welcome.text:
            welcome = await self.copy.repository.get(prompt)
        await self._menu_text(chat_id, welcome, markup, update_id)

    async def _menu_text(
        self,
        chat_id: int,
        value: RichText,
        markup: ReplyKeyboardMarkup | ReplyKeyboardRemove,
        update_id: int | None,
    ) -> None:
        if self.refresh is None:
            await send_text(self.bot, chat_id, value, reply_markup=markup)
        else:
            await self.refresh.show(
                chat_id, value, markup, reason=Reason.EXPLICIT, update_id=update_id
            )

    @staticmethod
    def prompt_key(markup: ReplyKeyboardMarkup | ReplyKeyboardRemove) -> str:
        return "menu.empty" if isinstance(markup, ReplyKeyboardRemove) else MENU_PROMPT
