"""Shared, lossless delivery of SQL content and structured plain documents."""

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockUnion,
    InputRichMessage,
    MessageEntity,
    ReplyKeyboardMarkup,
    RichMessageButton,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import split

Markup = InlineKeyboardMarkup | ReplyKeyboardMarkup


async def send_text(
    bot: Bot, chat_id: int, value: RichText, *, reply_markup: Markup | None = None
) -> None:
    chunks = split(value)
    for index, chunk in enumerate(chunks):
        await bot.send_message(
            chat_id,
            chunk.text,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in chunk.entities],
            parse_mode=None,
            reply_markup=reply_markup if index == len(chunks) - 1 else None,
        )


def _document_text(title: RichText, body: RichText) -> RichText:
    separator = "\n\n" if title.text and body.text else ""
    shift = utf16_length(title.text + separator)
    entities = title.entities
    if title.text and not entities:
        entities = (Entity("bold", 0, utf16_length(title.text)),)
    entities += tuple(
        Entity(entity.type, entity.offset + shift, entity.length, entity.attributes)
        for entity in body.entities
    )
    return RichText(title.text + separator + body.text, entities)


async def send_document(
    bot: Bot,
    chat_id: int,
    title: RichText,
    body: RichText,
    *,
    actions: tuple[tuple[str, str], ...] = (),
) -> None:
    value = _document_text(title, body)
    if not value.text:
        return
    if not title.entities and not body.entities and utf16_length(value.text) <= 4096:
        blocks: list[InputRichBlockUnion] = []
        if title.text:
            blocks.append(InputRichBlockSectionHeading(text=title.text, size=1))
        if body.text:
            blocks.append(InputRichBlockParagraph(text=body.text))
        if actions:
            blocks.append(
                InputRichBlockButtons(
                    buttons=[
                        RichMessageButton(text=text, callback_data=data) for text, data in actions
                    ]
                )
            )
        try:
            await bot.send_rich_message(chat_id, rich_message=InputRichMessage(blocks=blocks))
            return
        except TelegramBadRequest:
            pass
    markup = (
        InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=text, callback_data=data)] for text, data in actions
            ]
        )
        if actions
        else None
    )
    await send_text(bot, chat_id, value, reply_markup=markup)
