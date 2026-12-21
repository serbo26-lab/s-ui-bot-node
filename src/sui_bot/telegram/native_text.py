"""Translate native entity ranges into Rich Message nodes with a lossless fallback."""

from collections.abc import Callable

from aiogram.types import (
    InputRichBlockBlockQuotation,
    InputRichBlockExpandableBlockQuotation,
    InputRichBlockParagraph,
    InputRichBlockPreformatted,
    InputRichBlockUnion,
    RichTextBold,
    RichTextCode,
    RichTextCustomEmoji,
    RichTextDateTime,
    RichTextEmailAddress,
    RichTextItalic,
    RichTextPhoneNumber,
    RichTextSpoiler,
    RichTextStrikethrough,
    RichTextTextMention,
    RichTextUnderline,
    RichTextUnion,
    RichTextUrl,
    User,
)

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import fragment

STYLES: dict[str, Callable[[RichTextUnion], RichTextUnion]] = {
    "bold": lambda text: RichTextBold(text=text),
    "italic": lambda text: RichTextItalic(text=text),
    "underline": lambda text: RichTextUnderline(text=text),
    "strikethrough": lambda text: RichTextStrikethrough(text=text),
    "spoiler": lambda text: RichTextSpoiler(text=text),
    "code": lambda text: RichTextCode(text=text),
}
BLOCKS = {"pre", "blockquote", "expandable_blockquote"}
ATTRIBUTES = {
    **dict.fromkeys(STYLES, frozenset()),
    **dict.fromkeys(
        ("url", "email", "phone_number", "blockquote", "expandable_blockquote"), frozenset()
    ),
    "text_link": frozenset({"url"}),
    "text_mention": frozenset({"user"}),
    "date_time": frozenset({"unix_time", "date_time_format"}),
    "custom_emoji": frozenset({"custom_emoji_id"}),
    "pre": frozenset({"language"}),
}


class _Unsupported(ValueError):
    pass


def _check_metadata(value: RichText) -> None:
    for entity in value.entities:
        allowed = ATTRIBUTES.get(entity.type)
        if allowed is None or entity.attributes.keys() - allowed:
            raise _Unsupported()


def _wrap(entity: Entity, original: str, inner: RichTextUnion) -> RichTextUnion:
    if (
        entity.type == "spoiler"
        and isinstance(inner, str)
        and inner.startswith(("https://", "http://"))
    ):
        return RichTextSpoiler(text=RichTextCode(text=inner))
    if entity.type in STYLES:
        return STYLES[entity.type](inner)
    if entity.type in {"url", "text_link"}:
        return RichTextUrl(
            text=inner, url=original if entity.type == "url" else entity.attributes["url"]
        )
    if entity.type == "text_mention":
        return RichTextTextMention(text=inner, user=User.model_validate(entity.attributes["user"]))
    if entity.type == "date_time":
        return RichTextDateTime(
            text=inner,
            unix_time=entity.attributes["unix_time"],
            date_time_format=entity.attributes["date_time_format"],
        )
    if entity.type == "email":
        return RichTextEmailAddress(text=inner, email_address=original)
    if entity.type == "phone_number":
        return RichTextPhoneNumber(text=inner, phone_number=original)
    raise _Unsupported()


def _segment(value: RichText, encoded: bytes, lower: int, upper: int) -> RichTextUnion:
    active = [
        entity
        for entity in value.entities
        if entity.offset <= lower and entity.offset + entity.length >= upper
    ]
    original = encoded[lower * 2 : upper * 2].decode("utf-16-le")
    emojis = [entity for entity in active if entity.type == "custom_emoji"]
    inner: RichTextUnion = original
    if emojis:
        if len(emojis) != 1 or emojis[0].offset != lower or emojis[0].length != upper - lower:
            raise _Unsupported()
        inner = RichTextCustomEmoji(
            custom_emoji_id=emojis[0].attributes["custom_emoji_id"], alternative_text=original
        )
    for entity in reversed(active):
        if entity.type != "custom_emoji":
            whole = encoded[entity.offset * 2 : (entity.offset + entity.length) * 2].decode(
                "utf-16-le"
            )
            inner = _wrap(entity, whole, inner)
    return inner


def _inline(value: RichText) -> RichTextUnion:
    _check_metadata(value)
    if not value.entities:
        return value.text
    encoded = value.text.encode("utf-16-le")
    points = sorted(
        {
            0,
            len(encoded) // 2,
            *(entity.offset for entity in value.entities),
            *(entity.offset + entity.length for entity in value.entities),
        }
    )
    return [
        _segment(value, encoded, lower, upper)
        for lower, upper in zip(points, points[1:], strict=False)
    ]


def inline(value: RichText) -> RichTextUnion | None:
    try:
        return _inline(value)
    except ValueError, KeyError, TypeError:
        return None


def _outer_blocks(value: RichText) -> list[tuple[int, Entity]]:
    selected = sorted(
        ((index, entity) for index, entity in enumerate(value.entities) if entity.type in BLOCKS),
        key=lambda item: (item[1].offset, -item[1].length, item[1].type == "pre"),
    )
    result: list[tuple[int, Entity]] = []
    upper = 0
    for index, entity in selected:
        if not result or entity.offset >= upper:
            result.append((index, entity))
            upper = entity.offset + entity.length
        elif entity.offset + entity.length > upper:
            raise _Unsupported()
    return result


def _blocks(value: RichText, depth: int) -> list[InputRichBlockUnion]:
    if depth > 16:
        raise _Unsupported()
    _check_metadata(value)
    selected = _outer_blocks(value)
    if not selected:
        return [InputRichBlockParagraph(text=_inline(value))] if value.text else []
    result: list[InputRichBlockUnion] = []
    lower = 0
    for index, entity in selected:
        if entity.offset > lower:
            result.append(
                InputRichBlockParagraph(text=_inline(fragment(value, lower, entity.offset)))
            )
        without = RichText(
            value.text, tuple(item for pos, item in enumerate(value.entities) if pos != index)
        )
        inner = fragment(without, entity.offset, entity.offset + entity.length)
        if entity.type == "pre":
            result.append(
                InputRichBlockPreformatted(
                    text=_inline(inner), language=entity.attributes.get("language")
                )
            )
        else:
            nested = _blocks(inner, depth + 1)
            if entity.type == "blockquote":
                result.append(InputRichBlockBlockQuotation(blocks=nested))
            else:
                result.append(InputRichBlockExpandableBlockQuotation(blocks=nested))
        lower = entity.offset + entity.length
    if lower < utf16_length(value.text):
        result.append(
            InputRichBlockParagraph(text=_inline(fragment(value, lower, utf16_length(value.text))))
        )
    return result


def blocks(value: RichText) -> list[InputRichBlockUnion] | None:
    try:
        return _blocks(value, 0)
    except ValueError, KeyError, TypeError:
        return None
