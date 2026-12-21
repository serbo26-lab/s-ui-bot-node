"""Shared, lossless delivery of SQL content and structured plain documents."""

from dataclasses import replace
from typing import NamedTuple

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichBlockButtons,
    InputRichBlockDetails,
    InputRichBlockParagraph,
    InputRichBlockUnion,
    InputRichMessage,
    LinkPreviewOptions,
    Message,
    MessageEntity,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    RichMessageButton,
    RichTextBold,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.telegram.confirmations import require_message
from sui_bot.telegram.native_text import blocks, inline


class LinkDetails(NamedTuple):
    """Collapsed addresses in rich cards, masked addresses in ordinary messages."""

    summary: RichText
    addresses: RichText


Details = tuple[RichText, RichText]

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
            link_preview_options=method.link_preview_options,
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
            link_preview_options=LinkPreviewOptions(is_disabled=True)
            if any(e.type == "spoiler" for e in value.entities)
            else None,
            reply_markup=reply_markup if index == len(chunks) - 1 else None,
        )
        for index, chunk in enumerate(chunks)
    ]


def document_text(title: RichText, body: RichText) -> RichText:
    entities = title.entities
    if title.text and not entities:
        entities = (Entity("bold", 0, utf16_length(title.text)),)
    return document_text_body(RichText(title.text, entities), body)


def with_details(body: RichText, details: Details | None) -> RichText:
    if not details:
        return body
    summary, more = details
    if isinstance(details, LinkDetails):
        more = RichText(
            more.text,
            tuple(replace(e, type="spoiler") if e.type == "code" else e for e in more.entities),
        )
    return document_text_body(body, document_text(summary, more))


def document_text_body(first: RichText, second: RichText) -> RichText:
    separator = "\n\n" if first.text and second.text else ""
    shift = utf16_length(first.text + separator)
    moved = tuple(Entity(e.type, e.offset + shift, e.length, e.attributes) for e in second.entities)
    return RichText(first.text + separator + second.text, first.entities + moved)


def mask_links(body: RichText, details: Details | None) -> bool:
    return isinstance(details, LinkDetails) or any(e.type == "spoiler" for e in body.entities)


def native_document(
    title: RichText, body: RichText, details: Details | None = None
) -> InputRichMessage | None:
    if utf16_length(document_text(title, with_details(body, details)).text) > 4096:
        return None
    spoilers = mask_links(body, details)
    if not details and not spoilers and (title.entities or body.entities):
        return None
    result: list[InputRichBlockUnion] = []
    if title.text:
        heading = inline(title)
        if heading is None:
            return None
        result.append(
            InputRichBlockParagraph(text=heading if title.entities else RichTextBold(text=heading))
        )
    parts = blocks(body)
    if parts is None:
        return None
    result.extend(parts)
    if details:
        summary = inline(details[0])
        more = blocks(details[1])
        if not summary or not more:
            return None
        result.append(InputRichBlockDetails(summary=summary, blocks=more))
    return InputRichMessage(blocks=result, skip_entity_detection=True if spoilers else None)


async def send_document(
    bot: Bot,
    chat_id: int,
    title: RichText,
    body: RichText,
    *,
    actions: tuple[tuple[str, str], ...] = (),
    details: Details | None = None,
) -> list[Message]:
    value = document_text(title, with_details(body, details))
    if not value.text:
        return []
    native = native_document(title, body, details)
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
    bot: Bot,
    chat_id: int,
    message_id: int,
    title: RichText,
    body: RichText,
    *,
    details: Details | None = None,
) -> None:
    value = document_text(title, with_details(body, details))
    if not value.text or utf16_length(value.text) > 4096:
        raise ValueError("An editable card must have 1..4096 UTF-16 units")
    empty = InlineKeyboardMarkup(inline_keyboard=[])
    native = native_document(title, body, details)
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
            link_preview_options=LinkPreviewOptions(is_disabled=True)
            if any(e.type == "spoiler" for e in value.entities)
            else None,
            reply_markup=empty,
        )
        require_message(confirmed, chat_id, message_id)
    except TelegramBadRequest as error:
        if "message is not modified" not in error.message:
            raise
