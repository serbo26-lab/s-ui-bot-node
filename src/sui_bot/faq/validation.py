"""Validate editable labels and URL destinations without fetching external content."""

import re
from urllib.parse import urlsplit

from sui_bot.content.models import utf16_length

ROUTE = re.compile(r"[a-z][a-z0-9_.:]{0,63}")


def validate_title(value: str) -> None:
    if not value.strip() or utf16_length(value) > 256 or any(ord(char) < 32 for char in value):
        raise ValueError("FAQ titles must be nonempty, single-line labels up to 256 UTF-16 units")


def validate_url(value: str) -> None:
    if not value or len(value) > 2048 or any(char.isspace() or ord(char) < 32 for char in value):
        raise ValueError("Invalid FAQ button URL")
    try:
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https", "tg"}
            or not url.hostname
            or url.username is not None
            or url.password is not None
            or url.port == 0
        ):
            raise ValueError("Invalid FAQ button URL")
        if url.scheme in {"http", "https"}:
            url.hostname.encode("idna")
    except ValueError, UnicodeError:
        raise ValueError("Invalid FAQ button URL") from None


def validate_id(value: int) -> None:
    if type(value) is not int or not 0 <= value <= 9_223_372_036_854_775_807:
        raise ValueError("Invalid FAQ entry ID")


def validate_route(value: str) -> None:
    if not ROUTE.fullmatch(value):
        raise ValueError("Invalid FAQ route key")
