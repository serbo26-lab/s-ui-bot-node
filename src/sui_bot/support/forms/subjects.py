"""Locally derive a short topic without copying concealed text into the inbox."""

import re
import unicodedata

import aiosqlite

from sui_bot.content.store import snapshot
from sui_bot.support.models import Payload

PRIVATE = frozenset({"spoiler", "url", "text_link", "email", "phone_number", "text_mention"})


async def subject(conn: aiosqlite.Connection, payload: Payload, *, album: bool) -> str:
    if payload.content_type == "text" and not payload.body.text.strip():
        raise ValueError("Empty support message")
    line = " ".join(
        "".join(ch for ch in payload.body.text if unicodedata.category(ch) != "Cf").split()
    )
    if line and not (
        any(e.type in PRIVATE for e in payload.body.entities)
        or re.search(r"://|@|\b(?:код|пароль|pin|otp)\b", line, re.IGNORECASE)
        or sum(ch.isdecimal() for ch in line) >= 4
    ):
        if len(line) <= 56:
            return line
        return line[:55].rstrip() + "…"
    kind = "album" if album else payload.content_type
    value = await snapshot(conn, "support.subject." + kind)
    return value.value.text
