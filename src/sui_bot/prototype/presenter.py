"""Send a native rich card or its complete ordinary-message equivalent."""

import logging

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
    KeyboardButton,
    ReplyKeyboardMarkup,
    RichMessageButton,
    RichTextBold,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.information.repository import InformationRepository
from sui_bot.prototype import cards
from sui_bot.prototype.cards import Card
from sui_bot.prototype.copy import Copy
from sui_bot.telegram.content import send_document, send_text
from sui_bot.telegram.links import can_copy
from sui_bot.telegram.templates import bot_template

MENU = ("trial", "catalog", "subscriptions", "profile", "support", "faq", "proxy", "information")
MENU_PROMPT = "menu.prompt"


class Presenter:
    def __init__(
        self, bot: Bot, copy: Copy, information: InformationRepository | None = None
    ) -> None:
        self.bot, self.copy = bot, copy
        self.information = information

    async def keyboard(self) -> ReplyKeyboardMarkup:
        visible = self.information is not None and (await self.information.get()).visibility.enabled
        selected = tuple(key for key in MENU if key != "information" or visible)
        labels = await self.copy.values(*(f"menu.{key}" for key in selected), "menu.admin")
        rows = [[KeyboardButton(text=labels[0])]]
        rows.extend(
            [KeyboardButton(text=value) for value in labels[i : i + 2]]
            for i in range(1, len(labels), 2)
        )
        return ReplyKeyboardMarkup(
            keyboard=rows, resize_keyboard=True, is_persistent=True, one_time_keyboard=False
        )

    async def menu(self, chat_id: int) -> None:
        await send_text(
            self.bot,
            chat_id,
            await self.copy.repository.get(MENU_PROMPT),
            reply_markup=await self.keyboard(),
        )

    async def start(self, chat_id: int) -> None:
        welcome = await self.copy.repository.get("welcome")
        try:
            welcome = await bot_template(self.bot, welcome)
        except ValueError:
            logging.getLogger(__name__).warning("welcome_template_unavailable")
            welcome = await self.copy.repository.get(MENU_PROMPT)
        if not welcome.text:
            welcome = await self.copy.repository.get(MENU_PROMPT)
        await send_text(
            self.bot,
            chat_id,
            welcome,
            reply_markup=await self.keyboard(),
        )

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
