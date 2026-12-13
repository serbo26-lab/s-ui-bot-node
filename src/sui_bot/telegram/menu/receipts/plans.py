"""Freeze only private text chunks with the requested keyboard on their final step."""

import hashlib
import json
from uuid import uuid4

from aiogram.methods import SendMessage

from sui_bot.identifiers import positive
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.menu.receipts.models import Keyboard, Reason, fingerprint

SCOPE = "menu.keyboard"


def requests(
    actor_id: int, keyboard: Keyboard, methods: list[SendMessage]
) -> list[tuple[str, str]]:
    positive(actor_id)
    if not 1 <= len(methods) <= 128:
        raise ValueError("A menu delivery requires one to 128 text chunks")
    for index, method in enumerate(methods):
        if not isinstance(method, SendMessage) or method.chat_id != actor_id:
            raise ValueError("A menu plan requires private text messages")
        markup = method.reply_markup
        if index == len(methods) - 1:
            if not isinstance(markup, Keyboard) or fingerprint(markup) != fingerprint(keyboard):
                raise ValueError("The final text chunk must carry the planned keyboard")
        elif markup is not None:
            raise ValueError("Only the final menu chunk can carry a keyboard")
    return [freeze(method, actor_id) for method in methods]


def reference(reason: Reason, actor_id: int, update_id: int | None) -> str:
    if reason == Reason.PERIODIC:
        if update_id is not None:
            raise ValueError("Periodic menu delivery has no source update")
        return uuid4().hex
    if update_id is None:
        raise ValueError("Event menu delivery requires its source update")
    positive(update_id)
    return hashlib.sha256(json.dumps([reason.value, actor_id, update_id]).encode()).hexdigest()
