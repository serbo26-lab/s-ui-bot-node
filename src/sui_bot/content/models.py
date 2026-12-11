"""Platform-neutral rich text values using Telegram's UTF-16 offsets."""

from dataclasses import dataclass, field
from typing import Any


def utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


@dataclass(frozen=True)
class Entity:
    type: str
    offset: int
    length: int
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {**self.attributes, "type": self.type, "offset": self.offset, "length": self.length}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Entity:
        attributes = {
            key: value for key, value in data.items() if key not in {"type", "offset", "length"}
        }
        return cls(data["type"], data["offset"], data["length"], attributes)


@dataclass(frozen=True)
class RichText:
    text: str
    entities: tuple[Entity, ...] = ()

    def __post_init__(self) -> None:
        boundaries = {0}
        size = 0
        for character in self.text:
            size += utf16_length(character)
            boundaries.add(size)
        for entity in self.entities:
            if (
                entity.offset not in boundaries
                or entity.offset + entity.length not in boundaries
                or entity.length <= 0
            ):
                raise ValueError("Entity is outside the text or splits a UTF-16 surrogate pair")
