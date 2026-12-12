"""Versioned album metadata and strict decoding of retained legacy media groups."""

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from sui_bot.content.media import Attachment, MediaKind, check_reference
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.support.models import Payload


class MediaUnavailable(ValueError):
    def __init__(self) -> None:
        super().__init__("Stored support media is unavailable or has an unsupported format")


class StoredPart(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    type: MediaKind
    file_id: str = Field(repr=False)
    file_name: str | None = Field(default=None, repr=False)
    mime_type: str | None = Field(default=None, repr=False)
    caption_text: str | None = Field(default=None, repr=False)
    caption_entities: list[dict[str, Any]] = Field(default_factory=list, repr=False)

    @field_validator("file_id")
    @classmethod
    def reference(cls, value: str) -> str:
        return check_reference(value)

    def part(self, fallback: RichText) -> Attachment:
        if self.caption_text is None and self.caption_entities:
            raise MediaUnavailable()
        caption = (
            fallback
            if self.caption_text is None
            else RichText(
                self.caption_text, tuple(Entity.from_dict(item) for item in self.caption_entities)
            )
        )
        return Attachment(self.type, self.file_id, caption, self.file_name, self.mime_type)


def album(parts: tuple[Attachment, ...]) -> Payload:
    if len(parts) < 2:
        raise ValueError("A Telegram album requires two to ten supported media elements")
    return group_snapshot(parts)


def group_snapshot(parts: tuple[Attachment, ...]) -> Payload:
    """One or more known elements; Telegram sends no album completion marker."""
    if not 1 <= len(parts) <= 10 or any(item.kind == "voice" for item in parts):
        raise ValueError("A Telegram media group requires one to ten supported media elements")
    kinds = {item.kind for item in parts}
    if kinds.intersection({"document", "audio"}) and len(kinds) > 1:
        raise ValueError("Telegram document/audio albums must use one media kind")
    items = [
        StoredPart(
            type=item.kind,
            file_id=item.file_id,
            file_name=item.file_name,
            mime_type=item.mime_type,
            caption_text=item.caption.text,
            caption_entities=[entity.to_dict() for entity in item.caption.entities],
        ).model_dump(exclude_none=True)
        for item in parts
    ]
    chunks: list[str] = []
    entities: list[Entity] = []
    offset = 0
    for item in parts:
        if not item.caption.text:
            continue
        if chunks:
            chunks.append("\n")
            offset += 1
        chunks.append(item.caption.text)
        for entity in item.caption.entities:
            entities.append(
                Entity(entity.type, entity.offset + offset, entity.length, entity.attributes)
            )
        offset += utf16_length(item.caption.text)
    return Payload(
        RichText("".join(chunks), tuple(entities)),
        "album",
        json.dumps({"version": 2, "items": items}, ensure_ascii=False, separators=(",", ":")),
        mime_type="application/json",
    )


def decode_album(raw: str, fallback: RichText) -> list[Attachment]:
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            version = value.get("version", 2)
            if set(value) - {"version", "items"} or type(version) is not int or version != 2:
                raise MediaUnavailable()
            value = value.get("items")
        if not isinstance(value, list) or not 1 <= len(value) <= 10:
            raise MediaUnavailable()
        return [
            StoredPart.model_validate(item).part(fallback if index == 0 else RichText(""))
            for index, item in enumerate(value)
        ]
    except ValueError, KeyError, TypeError:
        raise MediaUnavailable() from None


def stored_media(
    content_type: str,
    body: RichText,
    file_id: str | None,
    file_name: str | None = None,
    mime_type: str | None = None,
) -> list[Attachment]:
    if content_type == "text":
        return []
    if not file_id:
        raise MediaUnavailable()
    if content_type in {"album", "media_group"}:
        return decode_album(file_id, body)
    try:
        return [
            StoredPart.model_validate(
                {
                    "type": content_type,
                    "file_id": file_id,
                    "file_name": file_name,
                    "mime_type": mime_type,
                }
            ).part(body),
        ]
    except ValidationError:
        raise MediaUnavailable() from None
