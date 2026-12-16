"""Validate displayed button URLs without fetching any remote destination."""

from urllib.parse import urlsplit

from sui_bot.content.models import utf16_length


def validate_displayed_url(value: str) -> str:
    if utf16_length(value) > 2048:
        raise ValueError("A URL must fit its complete native preview")
    validate_button_url(value)
    return value


def validate_button_url(value: str) -> None:
    error = "Invalid button URL"
    if not value or len(value) > 2048 or any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError(error)
    try:
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https", "tg"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.port == 0
        ):
            raise ValueError(error)
        if url.scheme in {"http", "https"}:
            url.hostname.encode("idna")
    except ValueError:
        raise ValueError(error) from None
