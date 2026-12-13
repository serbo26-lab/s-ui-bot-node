"""Shared, lossless delivery of SQL content and structured plain documents."""

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    InputRichBlockParagraph,
    InputRichBlockSectionHeading,
    InputRichBlockUnion,
    InputRichMessage,
    Message,
    MessageEntity,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    RichMessageButton,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.telegram.confirmations import require_message

Markup = InlineKeyboardMarkup | ReplyKeyboardMarkup | ReplyKeyboardRemove


async def send_text(
    bot: Bot, chat_id: int, value: RichText, *, reply_markup: Markup | None = None
) -> list[Message]:
    return [
        await bot.send_message(
            chat_id,
            method.text,
            entities=method.entities,
            parse_mode=None,
            reply_markup=method.reply_markup,
        )
        for method in text_methods(chat_id, value, reply_markup=reply_markup)
    ]


def text_methods(
    chat_id: int, value: RichText, *, reply_markup: Markup | None = None
) -> list[SendMessage]:
    """One shared native text plan for immediate or durable transport."""
    chunks = split(value)
    return [
        SendMessage(
            chat_id=chat_id,
            text=chunk.text,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in chunk.entities],
            parse_mode=None,
            reply_markup=reply_markup if index == len(chunks) - 1 else None,
        )
        for index, chunk in enumerate(chunks)
    ]


def document_text(title: RichText, body: RichText) -> RichText:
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


def native_document(title: RichText, body: RichText) -> InputRichMessage | None:
    if title.entities or body.entities or utf16_length(document_text(title, body).text) > 4096:
        return None
    blocks: list[InputRichBlockUnion] = []
    if title.text:
        blocks.append(InputRichBlockSectionHeading(text=title.text, size=1))
    if body.text:
        blocks.append(InputRichBlockParagraph(text=body.text))
    return InputRichMessage(blocks=blocks)


async def send_document(
    bot: Bot,
    chat_id: int,
    title: RichText,
    body: RichText,
    *,
    actions: tuple[tuple[str, str], ...] = (),
) -> list[Message]:
    value = document_text(title, body)
    if not value.text:
        return []
    native = native_document(title, body)
    if native is not None:
        if actions:
            assert native.blocks is not None
            native.blocks.append(
                InputRichBlockButtons(
                    buttons=[
                        RichMessageButton(text=text, callback_data=data) for text, data in actions
                    ]
                )
            )
        try:
            message = await bot.send_rich_message(chat_id, rich_message=native)
            return [message]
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
    return await send_text(bot, chat_id, value, reply_markup=markup)


async def edit_document(
    bot: Bot, chat_id: int, message_id: int, title: RichText, body: RichText
) -> None:
    value = document_text(title, body)
    if not value.text or utf16_length(value.text) > 4096:
        raise ValueError("An editable card must have 1..4096 UTF-16 units")
    empty = InlineKeyboardMarkup(inline_keyboard=[])
    native = native_document(title, body)
    if native is not None:
        try:
            confirmed = await bot.edit_message_text(
                chat_id=chat_id, message_id=message_id, rich_message=native, reply_markup=empty
            )
            require_message(confirmed, chat_id, message_id)
            return
        except TelegramBadRequest as error:
            if "message is not modified" in error.message:
                return
    try:
        confirmed = await bot.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=value.text,
            entities=[MessageEntity.model_validate(entity.to_dict()) for entity in value.entities],
            parse_mode=None,
            reply_markup=empty,
        )
        require_message(confirmed, chat_id, message_id)
    except TelegramBadRequest as error:
        if "message is not modified" not in error.message:
            raise
