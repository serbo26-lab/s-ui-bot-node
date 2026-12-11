"""Split formatted text on UTF-16 boundaries without dropping entity metadata."""

from bisect import bisect_right

from sui_bot.content.models import Entity, RichText, utf16_length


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
        entities = tuple(
            Entity(
                entity.type,
                max(entity.offset, lower) - lower,
                min(entity.offset + entity.length, upper) - max(entity.offset, lower),
                entity.attributes,
            )
            for entity in value.entities
            if entity.offset < upper and entity.offset + entity.length > lower
        )
        result.append(RichText(value.text[start:end], entities))
        start = end
    return tuple(result)
