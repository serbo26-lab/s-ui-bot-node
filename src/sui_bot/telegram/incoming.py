"""Lossless native message extraction; authorization belongs to the calling route."""

from dataclasses import dataclass, field

from aiogram.types import Audio, Document, Message, Video, Voice

from sui_bot.content.models import Entity, RichText
from sui_bot.support.models import ContentType, Payload


class UnsupportedMessage(ValueError):
    def __init__(self) -> None:
        super().__init__("Unsupported support message content")


def message_text(message: Message, *, caption: bool = False) -> RichText:
    text = message.caption if caption else message.text
    entities = message.caption_entities if caption else message.entities
    if text is None and not caption:
        raise ValueError("A text message must answer the current prompt")
    return RichText(
        text or "",
        tuple(
            Entity.from_dict(item.model_dump(mode="json", exclude_none=True))
            for item in entities or ()
        ),
    )


@dataclass(frozen=True)
class Incoming:
    payload: Payload = field(repr=False)
    media_group_id: str | None = field(default=None, repr=False)


def support_message(message: Message) -> Incoming:
    if message.text is not None:
        return Incoming(Payload(message_text(message)))
    if message.animation is not None or message.live_photo is not None:
        raise UnsupportedMessage()
    if message.photo:
        photo = max(message.photo, key=lambda item: (item.width * item.height, item.file_size or 0))
        return Incoming(
            Payload(message_text(message, caption=True), "photo", photo.file_id),
            message.media_group_id,
        )
    candidates: tuple[tuple[ContentType, Document | Video | Audio | Voice | None], ...] = (
        ("document", message.document),
        ("video", message.video),
        ("audio", message.audio),
        ("voice", message.voice),
    )
    for kind, attachment in candidates:
        if attachment is not None:
            return Incoming(
                Payload(
                    message_text(message, caption=True),
                    kind,
                    attachment.file_id,
                    getattr(attachment, "file_name", None),
                    attachment.mime_type,
                ),
                message.media_group_id,
            )
    raise UnsupportedMessage()
