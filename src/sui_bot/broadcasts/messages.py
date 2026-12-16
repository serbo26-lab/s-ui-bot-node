"""One text or photo draft preserves native text and opaque Telegram media references."""

from dataclasses import dataclass, field

from sui_bot.content.media import check_reference
from sui_bot.content.models import RichText, utf16_length
from sui_bot.content.urls import validate_button_url


@dataclass(frozen=True)
class BroadcastBody:
    text: RichText = field(repr=False)
    photo: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if utf16_length(self.text.text) > 32768:
            raise ValueError("The broadcast input exceeds the supported native text size")
        if self.photo is not None:
            check_reference(self.photo)
        elif not self.text.text.strip():
            raise ValueError("A text broadcast requires nonempty text")


@dataclass(frozen=True)
class UrlButton:
    label: str
    url: str = field(repr=False)

    def __post_init__(self) -> None:
        if not self.label.strip() or any(ord(char) < 32 for char in self.label):
            raise ValueError("A broadcast URL button needs a nonempty single-line label")
        validate_button_url(self.url)


def parse_buttons(value: str) -> tuple[UrlButton, ...]:
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if not 1 <= len(lines) <= 8:
        raise ValueError("Enter between one and eight labelled URL buttons")
    result = []
    for line in lines:
        label, separator, url = line.partition("|")
        if not separator:
            raise ValueError("Each URL button requires label | URL")
        result.append(UrlButton(label.strip(), url.strip()))
    return tuple(result)
