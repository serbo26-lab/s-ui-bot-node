"""Strict positive identifiers representable by SQLite without boolean coercion."""


def positive(value: int) -> None:
    if type(value) is not int or not 1 <= value <= 9_223_372_036_854_775_807:
        raise ValueError("Invalid positive identifier")
