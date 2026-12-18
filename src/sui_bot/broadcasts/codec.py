"""Persist native payloads and selected identities without SDK defaults or mutation."""

import json
from dataclasses import asdict

from sui_bot.broadcasts.audiences import Audience, AudienceSelection
from sui_bot.broadcasts.messages import BroadcastBody, UrlButton
from sui_bot.content.codec import decode_text, encode_entities


def encode_body(body: BroadcastBody) -> str:
    return json.dumps(
        {"text": body.text.text, "entities": encode_entities(body.text), "photo": body.photo},
        ensure_ascii=False,
    )


def decode_body(value: str | None) -> BroadcastBody | None:
    if value is None:
        return None
    body = json.loads(value)
    return BroadcastBody(decode_text(body["text"], body["entities"]), body["photo"])


def encode_buttons(buttons: tuple[UrlButton, ...]) -> str:
    return json.dumps([asdict(button) for button in buttons], ensure_ascii=False)


def decode_buttons(value: str) -> tuple[UrlButton, ...]:
    return tuple(UrlButton(**item) for item in json.loads(value))


def encode_selection(value: AudienceSelection) -> str:
    return json.dumps(asdict(value), sort_keys=True)


def decode_selection(value: str | None) -> AudienceSelection | None:
    if value is None:
        return None
    data = json.loads(value)
    return AudienceSelection(
        Audience(data["kind"]),
        tuple(data["recipients"]),
        data["unreachable_warning"],
        data["excluded_unreachable"],
        data["excluded_administrators"],
    )
