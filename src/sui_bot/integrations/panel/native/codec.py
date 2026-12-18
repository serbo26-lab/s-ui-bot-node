"""Validate the native success envelope without retaining its diagnostic payload."""

import json
from typing import Never

from sui_bot.integrations.panel.errors import PanelError


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate native response member")
        result[key] = value
    return result


def invalid_constant(_value: str) -> Never:
    raise ValueError("Non-finite native JSON value")


def envelope(content: bytearray) -> object:
    try:
        value = json.loads(
            content, object_pairs_hook=unique_object, parse_constant=invalid_constant
        )
    except ValueError, RecursionError:
        raise PanelError("protocol_error", status=200) from None
    if not isinstance(value, dict) or type(value.get("success")) is not bool:
        raise PanelError("protocol_error", status=200)
    if not isinstance(value.get("msg"), str) or "obj" not in value:
        raise PanelError("protocol_error", status=200)
    if not value["success"]:
        if value["obj"] is not None:
            raise PanelError("protocol_error", status=200)
        raise PanelError("native_operation_failed", status=200)
    return value["obj"]
