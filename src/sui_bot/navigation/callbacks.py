"""Opaque 53-byte maximum callbacks, independent of object IDs or search length."""

import re

from sui_bot.navigation.models import NavigationUnavailable

TOKEN = re.compile(r"[A-Za-z0-9_-]{24}")
ACTION = re.compile(r"[a-z][a-z0-9_]{0,23}")
PREFIX = "nav:"


def callback_data(token: str, action: str) -> str:
    if not TOKEN.fullmatch(token) or not ACTION.fullmatch(action):
        raise ValueError("Invalid navigation callback reference")
    return PREFIX + token + ":" + action


def parse_callback(data: str) -> tuple[str, str]:
    parts = data.split(":")
    if (
        len(parts) != 3
        or parts[0] != "nav"
        or not TOKEN.fullmatch(parts[1])
        or not ACTION.fullmatch(parts[2])
    ):
        raise NavigationUnavailable()
    return parts[1], parts[2]
