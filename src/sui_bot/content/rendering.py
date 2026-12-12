"""Substitute declared variables without corrupting native entity positions."""

import re
from collections.abc import Mapping
from dataclasses import replace

from sui_bot.content.models import Entity, RichText, utf16_length

VARIABLE = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def render(template: RichText, variables: Mapping[str, str | RichText]) -> RichText:
    substitutions: list[tuple[int, int, int]] = []
    chunks: list[str] = []
    injected: list[Entity] = []
    output_size = 0
    previous = 0
    for match in VARIABLE.finditer(template.text):
        name = match[1]
        if name not in variables:
            raise ValueError(f"Missing content variable: {name}")
        value = variables[name]
        literal = template.text[previous : match.start()]
        output_size += utf16_length(literal)
        if isinstance(value, RichText):
            injected.extend(
                replace(entity, offset=output_size + entity.offset) for entity in value.entities
            )
            value = value.text
        start = utf16_length(template.text[: match.start()])
        end = utf16_length(template.text[: match.end()])
        substitutions.append((start, end, utf16_length(value)))
        chunks.extend((literal, value))
        output_size += utf16_length(value)
        previous = match.end()
    chunks.append(template.text[previous:])

    def translate(position: int) -> int:
        difference = 0
        for start, end, replacement_size in substitutions:
            if start < position < end:
                raise ValueError("A formatting boundary splits a content variable")
            if position >= end:
                difference += replacement_size - (end - start)
        return position + difference

    entities = tuple(
        replace(
            entity,
            offset=translate(entity.offset),
            length=translate(entity.offset + entity.length) - translate(entity.offset),
        )
        for entity in template.entities
    )
    return RichText("".join(chunks), (*entities, *injected))
