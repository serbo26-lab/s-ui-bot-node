"""Compact labels for summaries, preserving the identifying suffix."""


def subscription_label(name: str) -> str:
    """Customer-facing text only. Never use a label for links or identity."""
    return name if len(name) <= 24 else name[:8] + "…" + name[-4:]


def compact(value: str, limit: int) -> str:
    name = " ".join(value.split())
    if len(name) <= limit:
        return name
    return name[: limit - 10] + "…" + name[-9:]
