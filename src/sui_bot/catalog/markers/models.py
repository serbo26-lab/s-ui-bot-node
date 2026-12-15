"""Exact PLAN aliases map to commercial offers without recording client provenance."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import StringConstraints, TypeAdapter

Marker = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9_-]+$")]
MARKER = TypeAdapter(Marker)


class MarkerConflict(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The PLAN marker already identifies a different commercial offer")


@dataclass(frozen=True)
class Plan:
    marker: str
    offer_key: str
    title: str
