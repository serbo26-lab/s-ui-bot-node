"""Send the same card through widgets or an explicit text fallback."""

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    CopyTextButton,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichMessage,
    KeyboardButton,
    MessageEntity,
    ReplyKeyboardMarkup,
    RichMessageButton,
)

from sui_bot.prototype import cards
from sui_bot.prototype.cards import Card
from sui_bot.prototype.copy import Copy
from sui_bot.telegram.widgets import can_copy, widget_data, widget_html

MENU = ("trial", "catalog", "subscriptions", "profile", "support", "faq", "proxy")


class Presenter:
    def __init__(self, bot: Bot, copy: Copy) -> None:
        self.bot, self.copy = bot, copy

    async def start(self, chat_id: int) -> None:
        labels = await self.copy.values(*(f"menu.{key}" for key in MENU), "menu.admin")
        rows = [[KeyboardButton(text=labels[0])]]
        rows.extend(
            [KeyboardButton(text=value) for value in labels[i : i + 2]]
            for i in range(1, len(labels), 2)
        )
        await self.bot.send_message(
            chat_id,
            await self.copy.text("welcome"),
            reply_markup=ReplyKeyboardMarkup(
                keyboard=rows, resize_keyboard=True, is_persistent=True
            ),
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
        try:
            await self.bot.send_widget(
                chat_id,
                html=widget_html(),
                height=390,
                chat_data=widget_data(card.widget(await self.copy.text("error.request"))),
                caption=await self.copy.text("prototype.notice"),
                allow_queries=True,
                reply_markup=markup,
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
        title = await self.copy.text(kind + ".title")
        body = await self.copy.text(kind + ".body")
        back_action = "demo:subscription" if origin == "subscription" else "demo:menu"
        button = RichMessageButton(
            text=await self.copy.text("button.back"), callback_data=back_action
        )
        await self.bot.send_rich_message(
            chat_id,
            rich_message=InputRichMessage(
                blocks=[
                    InputRichBlockSectionHeading(text=title, size=1),
                    InputRichBlockParagraph(text=body),
                    InputRichBlockButtons(buttons=[button]),
                ]
            ),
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
        await self.bot.send_message(
            chat_id,
            url,
            entities=[MessageEntity(type="code", offset=0, length=len(url))],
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
        value = await self.copy.repository.get(key)
        await self.bot.send_message(
            chat_id,
            value.text,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in value.entities],
        )
