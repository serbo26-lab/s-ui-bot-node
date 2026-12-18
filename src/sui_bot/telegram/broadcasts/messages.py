"""Preview and delivery use the identical native message plan with URL-only buttons."""

from aiogram.methods.base import TelegramMethod
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from sui_bot.broadcasts.messages import BroadcastBody, UrlButton
from sui_bot.content.media import Attachment
from sui_bot.telegram.content import text_methods
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.incoming import message_text
from sui_bot.telegram.media import attachment_methods


def capture(message: Message) -> BroadcastBody:
    if message.media_group_id is not None:
        raise ValueError("A broadcast accepts one message, not an album")
    if message.animation is not None or message.live_photo is not None:
        raise ValueError("A broadcast accepts text or one ordinary photo")
    if message.text is not None and not message.photo:
        return BroadcastBody(message_text(message))
    if message.photo and message.text is None:
        photo = max(
            message.photo, key=lambda value: (value.width * value.height, value.file_size or 0)
        )
        return BroadcastBody(message_text(message, caption=True), photo.file_id)
    raise ValueError("A broadcast accepts text or one ordinary photo")


def plan(
    recipient_id: int, body: BroadcastBody, buttons: tuple[UrlButton, ...]
) -> list[tuple[str, str]]:
    if len(buttons) > 8:
        raise ValueError("A broadcast supports at most eight URL buttons")
    markup = (
        InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=button.label, url=button.url)] for button in buttons
            ]
        )
        if buttons
        else None
    )
    methods: list[TelegramMethod[Message]] = list(
        attachment_methods(recipient_id, Attachment("photo", body.photo, body.text))
        if body.photo is not None
        else text_methods(recipient_id, body.text)
    )
    methods[-1] = methods[-1].model_copy(update={"reply_markup": markup})
    return [freeze(method, recipient_id) for method in methods]
