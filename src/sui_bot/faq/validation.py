"""Validate editable labels and URL destinations without fetching external content."""

import re

from sui_bot.content.models import utf16_length
from sui_bot.content.urls import validate_button_url

ROUTE = re.compile(r"[a-z][a-z0-9_.:]{0,63}")
INVALID_URL = "Invalid FAQ button URL"


def validate_title(value: str) -> None:
    if not value.strip() or utf16_length(value) > 256 or any(ord(char) < 32 for char in value):
        raise ValueError("FAQ titles must be nonempty, single-line labels up to 256 UTF-16 units")


def validate_url(value: str) -> None:
    try:
        validate_button_url(value)
    except ValueError:
        raise ValueError(INVALID_URL) from None


def validate_id(value: int) -> None:
    if type(value) is not int or not 0 <= value <= 9_223_372_036_854_775_807:
        raise ValueError("Invalid FAQ entry ID")


def validate_route(value: str) -> None:
    if not ROUTE.fullmatch(value):
        raise ValueError("Invalid FAQ route key")
