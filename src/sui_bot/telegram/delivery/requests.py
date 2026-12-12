"""Allowlisted private-chat requests; persistence never contains a bot token."""

import json
from datetime import datetime
from typing import Any

from aiogram.client.default import Default
from aiogram.methods import (
    DeleteMessage,
    EditMessageReplyMarkup,
    EditMessageText,
    SendAudio,
    SendDocument,
    SendMessage,
    SendPhoto,
    SendRichMessage,
    SendVideo,
    SendVoice,
)
from aiogram.methods.base import TelegramMethod

from sui_bot.content.media import check_reference
from sui_bot.identifiers import positive

METHODS: dict[str, type[TelegramMethod[Any]]] = {
    method.__api_method__: method
    for method in (
        SendMessage,
        SendRichMessage,
        SendPhoto,
        SendDocument,
        SendVideo,
        SendAudio,
        SendVoice,
        EditMessageText,
        EditMessageReplyMarkup,
        DeleteMessage,
    )
}
FIXED_TARGET = frozenset({"editMessageText", "editMessageReplyMarkup", "deleteMessage"})


def freeze(method: TelegramMethod[Any], recipient_id: int) -> tuple[str, str]:
    try:
        name = method.__api_method__
        # Keep discriminator defaults in nested rich blocks and resolve SDK
        # defaults now rather than inheriting mutable bot defaults after restart.
        payload = method.model_dump(mode="python")
        encoded = json.dumps(
            payload,
            default=explicit_default,
            ensure_ascii=False,
            sort_keys=True,
            allow_nan=False,
            separators=(",", ":"),
        )
        thaw(name, encoded, recipient_id)
        return name, encoded
    except ValueError, TypeError:
        raise ValueError("Unsupported private Telegram delivery request") from None


def explicit_default(value: Any) -> Any:
    if isinstance(value, Default):
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError("Only frozen Telegram values and existing media references can be delivered")


def thaw(name: str, encoded: str, recipient_id: int) -> TelegramMethod[Any]:
    positive(recipient_id)
    try:
        payload = json.loads(encoded)
        method_type = METHODS[name]
        if (
            not isinstance(payload, dict)
            or payload.get("chat_id") != recipient_id
            or type(payload.get("chat_id")) is not int
            or set(payload) - set(method_type.model_fields)
            or any(
                payload.get(key) is not None and payload[key] is not False
                for key in (
                    "allow_paid_broadcast",
                    "business_connection_id",
                    "message_thread_id",
                    "direct_messages_topic_id",
                    "ephemeral_message_parameters",
                    "callback_query_id",
                )
            )
        ):
            raise ValueError("Invalid delivery request")
        if name in FIXED_TARGET:
            message_id = payload.get("message_id")
            if type(message_id) is not int:
                raise ValueError("A fixed delivery target requires a message identity")
            positive(message_id)
            if payload.get("inline_message_id"):
                raise ValueError("Only private-chat message targets are supported")
        references(payload)
        return method_type.model_validate(payload)
    except ValueError, KeyError, TypeError:
        raise ValueError("Unsupported private Telegram delivery request") from None


def fixed_message_id(name: str, encoded: str, recipient_id: int) -> int:
    value = getattr(thaw(name, encoded, recipient_id), "message_id", None)
    if type(value) is not int:
        raise ValueError("A fixed delivery target requires a message identity")
    positive(value)
    return value


def references(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"photo", "document", "video", "audio", "voice", "media"} and isinstance(
                child, str
            ):
                check_reference(child)
            else:
                references(child)
    elif isinstance(value, list):
        for child in value:
            references(child)
