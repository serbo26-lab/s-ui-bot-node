"""Split formatted text on UTF-16 boundaries without dropping entity metadata."""

from bisect import bisect_right

from sui_bot.content.models import Entity, RichText, utf16_length


def _entities(value: RichText, lower: int, upper: int) -> tuple[Entity, ...]:
    return tuple(
        Entity(
            entity.type,
            max(entity.offset, lower) - lower,
            min(entity.offset + entity.length, upper) - max(entity.offset, lower),
            entity.attributes,
        )
        for entity in value.entities
        if entity.offset < upper and entity.offset + entity.length > lower
    )


def fragment(value: RichText, lower: int, upper: int) -> RichText:
    if (
        type(lower) is not int
        or type(upper) is not int
        or not 0 <= lower <= upper <= utf16_length(value.text)
    ):
        raise ValueError("Invalid formatted text fragment")
    if any(
        entity.type == "custom_emoji"
        and (
            entity.offset < lower < entity.offset + entity.length
            or entity.offset < upper < entity.offset + entity.length
        )
        for entity in value.entities
    ):
        raise ValueError("A text fragment must keep custom emoji intact")
    try:
        text = value.text.encode("utf-16-le")[lower * 2 : upper * 2].decode("utf-16-le")
    except UnicodeError:
        raise ValueError("A text fragment must not split a UTF-16 surrogate pair") from None
    return RichText(text, _entities(value, lower, upper))


def split(value: RichText, max_units: int = 4096) -> tuple[RichText, ...]:
    if max_units < 1:
        raise ValueError("Text chunk size must be positive")
    boundaries = [0]
    for character in value.text:
        boundaries.append(boundaries[-1] + utf16_length(character))
    result = []
    start = 0
    while start < len(value.text):
        lower = boundaries[start]
        end = bisect_right(boundaries, lower + max_units) - 1
        # A custom emoji's alternate text must stay together in one entity.
        for entity in value.entities:
            if entity.type == "custom_emoji" and entity.offset < boundaries[end] < (
                entity.offset + entity.length
            ):
                end = bisect_right(boundaries, entity.offset) - 1
        if end <= start:
            raise ValueError("A character or custom emoji exceeds the text chunk size")
        upper = boundaries[end]
        entities = _entities(value, lower, upper)
        result.append(RichText(value.text[start:end], entities))
        start = end
    return tuple(result)
