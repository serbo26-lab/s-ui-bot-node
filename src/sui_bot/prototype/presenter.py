"""Send a native rich card or its complete ordinary-message equivalent."""

import logging
from collections.abc import Callable

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockUnion,
    InputRichMessage,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    RichMessageButton,
    RichTextBold,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.features.models import MENU_FEATURES
from sui_bot.features.repository import FeatureRepository
from sui_bot.prototype import cards
from sui_bot.prototype.cards import Card
from sui_bot.prototype.copy import Copy
from sui_bot.telegram.content import send_document, send_text
from sui_bot.telegram.links import can_copy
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

    async def card(self, chat_id: int, kind: str, *, text_only: bool = False) -> None:
        if kind == "catalog":
            card = await cards.catalog(self.copy)
        elif kind == "subscription":
            card = await cards.subscription(self.copy)
        else:
            card = await cards.invoice(self.copy, kind)
        if text_only:
            await self.text_card(chat_id, card)
            return
        labels = await self.copy.values("button.text_view", "button.close")
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text=labels[0], callback_data="demo:text:" + kind),
                    InlineKeyboardButton(text=labels[1], callback_data="demo:close"),
                ]
            ]
        )
        blocks: list[InputRichBlockUnion] = [
            InputRichBlockSectionHeading(text=card.title, size=1),
            InputRichBlockParagraph(text=card.description),
        ]
        blocks.extend(
            InputRichBlockParagraph(text=[RichTextBold(text=label), ": ", value])
            for label, value in card.rows
        )
        blocks.extend(
            InputRichBlockButtons(buttons=[RichMessageButton(text=text, callback_data=action)])
            for text, action in card.actions
        )
        blocks.append(InputRichBlockParagraph(text=await self.copy.text("prototype.notice")))
        try:
            await self.bot.send_rich_message(
                chat_id, rich_message=InputRichMessage(blocks=blocks), reply_markup=markup
            )
        except TelegramBadRequest:
            await self.text_card(chat_id, card)

    async def text_card(self, chat_id: int, card: Card) -> None:
        actions = [
            [InlineKeyboardButton(text=text, callback_data=action)] for text, action in card.actions
        ]
        actions.append(
            [
                InlineKeyboardButton(
                    text=await self.copy.text("button.close"), callback_data="demo:close"
                )
            ]
        )
        await self.bot.send_message(
            chat_id, card.plain(), reply_markup=InlineKeyboardMarkup(inline_keyboard=actions)
        )

    async def rich(self, chat_id: int, kind: str, origin: str = "menu") -> None:
        title = await self.copy.repository.get(kind + ".title")
        body = await self.copy.repository.get(kind + ".body")
        back_action = "demo:subscription" if origin == "subscription" else "demo:menu"
        await send_document(
            self.bot,
            chat_id,
            title,
            body,
            actions=((await self.copy.text("button.back"), back_action),),
        )

    async def links(self, chat_id: int) -> None:
        url, label = await self.copy.values("subscription.demo_url", "button.copy")
        rows = []
        if can_copy(url):
            rows.append([InlineKeyboardButton(text=label, copy_text=CopyTextButton(text=url))])
        rows.append(
            [
                InlineKeyboardButton(
                    text=await self.copy.text("button.back"), callback_data="demo:subscription"
                )
            ]
        )
        await send_text(
            self.bot,
            chat_id,
            RichText(url, (Entity("code", 0, utf16_length(url)),)),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    async def close(self, chat_id: int, message_id: int) -> None:
        try:
            await self.bot.delete_message(chat_id, message_id)
        except TelegramBadRequest:
            await self.bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[]),
            )

    async def simple(self, chat_id: int, key: str) -> None:
        await send_text(self.bot, chat_id, await self.copy.repository.get(key))
