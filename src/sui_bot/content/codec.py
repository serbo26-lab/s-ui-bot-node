"""One serialization boundary for original Telegram entity metadata."""

import json

from sui_bot.content.models import Entity, RichText


def encode_entities(value: RichText) -> str:
    return json.dumps([entity.to_dict() for entity in value.entities], ensure_ascii=False)


def decode_text(text: str, entities_json: str) -> RichText:
    return RichText(text, tuple(Entity.from_dict(item) for item in json.loads(entities_json)))
