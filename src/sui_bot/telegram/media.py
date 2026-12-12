"""Rich attachment blocks and lossless ordinary-media delivery plans."""

from typing import TypedDict

from aiogram.methods import SendAudio, SendDocument, SendMessage, SendPhoto, SendVideo, SendVoice
from aiogram.methods.base import TelegramMethod
from aiogram.types import (
    InputMediaAudio,
    InputMediaDocument,
    InputMediaPhoto,
    InputMediaVideo,
    InputMediaVoiceNote,
    InputRichBlockAudio,
    InputRichBlockDocument,
    InputRichBlockPhoto,
    InputRichBlockUnion,
    InputRichBlockVideo,
    InputRichBlockVoiceNote,
    Message,
    MessageEntity,
    RichBlockCaption,
)

from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.splitting import fragment, split
from sui_bot.telegram.native_text import blocks, inline


def _rich_media(attachment: Attachment, caption: RichBlockCaption | None) -> InputRichBlockUnion:
    reference = attachment.file_id
    match attachment.kind:
        case "photo":
            return InputRichBlockPhoto(photo=InputMediaPhoto(media=reference), caption=caption)
        case "document":
            return InputRichBlockDocument(
                document=InputMediaDocument(media=reference), caption=caption
            )
        case "video":
            return InputRichBlockVideo(video=InputMediaVideo(media=reference), caption=caption)
        case "audio":
            return InputRichBlockAudio(audio=InputMediaAudio(media=reference), caption=caption)
        case "voice":
            return InputRichBlockVoiceNote(
                voice_note=InputMediaVoiceNote(media=reference), caption=caption
            )


def rich_attachment(attachment: Attachment) -> list[InputRichBlockUnion] | None:
    if not attachment.caption.text:
        return [_rich_media(attachment, None)]
    value = inline(attachment.caption)
    if value is not None:
        return [_rich_media(attachment, RichBlockCaption(text=value))]
    rendered = blocks(attachment.caption)
    if rendered is None:
        return None
    return [_rich_media(attachment, None), *rendered]


class _Caption(TypedDict):
    chat_id: int
    caption: str | None
    caption_entities: list[MessageEntity]
    parse_mode: None


def _ordinary_media(attachment: Attachment, values: _Caption) -> TelegramMethod[Message]:
    match attachment.kind:
        case "photo":
            return SendPhoto(photo=attachment.file_id, **values)
        case "document":
            return SendDocument(document=attachment.file_id, **values)
        case "video":
            return SendVideo(video=attachment.file_id, **values)
        case "audio":
            return SendAudio(audio=attachment.file_id, **values)
        case "voice":
            return SendVoice(voice=attachment.file_id, **values)


def attachment_methods(chat_id: int, attachment: Attachment) -> list[TelegramMethod[Message]]:
    """The caller sends and persists each known result; this function performs no I/O."""
    chunks = split(attachment.caption, 1024)
    first = chunks[0] if chunks else RichText("")
    options: _Caption = {
        "chat_id": chat_id,
        "caption": first.text or None,
        "caption_entities": [
            MessageEntity.model_validate(entity.to_dict()) for entity in first.entities
        ],
        "parse_mode": None,
    }
    result = [_ordinary_media(attachment, options)]
    if len(chunks) > 1:
        remaining = fragment(
            attachment.caption, utf16_length(first.text), utf16_length(attachment.caption.text)
        )
        result.extend(
            SendMessage(
                chat_id=chat_id,
                text=chunk.text,
                parse_mode=None,
                entities=[
                    MessageEntity.model_validate(entity.to_dict()) for entity in chunk.entities
                ],
            )
            for chunk in split(remaining)
        )
    return result
