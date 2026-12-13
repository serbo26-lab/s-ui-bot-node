"""Strict positive identifiers representable by SQLite without boolean coercion."""

from typing import Annotated

from pydantic import Field

SQLITE_INTEGER_MAX = 9_223_372_036_854_775_807
Positive = Annotated[int, Field(strict=True, gt=0, le=SQLITE_INTEGER_MAX)]


def positive(value: int) -> None:
    if type(value) is not int or not 1 <= value <= SQLITE_INTEGER_MAX:
        raise ValueError("Invalid positive identifier")
