"""Compact labels for summaries, preserving the identifying suffix."""


def compact(value: str, limit: int) -> str:
    name = " ".join(value.split())
    if len(name) <= limit:
        return name
    return name[: limit - 10] + "…" + name[-9:]
