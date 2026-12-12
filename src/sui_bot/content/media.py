"""Transport-neutral references to media already held by Telegram."""

from dataclasses import dataclass, field
from typing import Literal

from sui_bot.content.models import RichText

MediaKind = Literal["photo", "document", "video", "audio", "voice"]


class InvalidAttachment(ValueError):
    def __init__(self) -> None:
        super().__init__("An attachment requires a supported kind and an opaque Telegram reference")


def check_reference(value: str) -> str:
    if (
        not value
        or "://" in value
        or value.startswith(("/", "\\"))
        or any(ord(char) < 32 or ord(char) == 127 for char in value)
    ):
        raise InvalidAttachment()
    return value


@dataclass(frozen=True)
class Attachment:
    kind: MediaKind
    file_id: str = field(repr=False)
    caption: RichText = field(repr=False)
    file_name: str | None = field(default=None, repr=False)
    mime_type: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.kind not in {"photo", "document", "video", "audio", "voice"}:
            raise InvalidAttachment()
        check_reference(self.file_id)
