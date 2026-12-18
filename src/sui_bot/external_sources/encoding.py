"""Bounded standard and URL-safe Base64 inputs share one strict decoder."""

import base64

MAX_BYTES = 256 * 1024
INVALID_ENCODING = "Invalid bounded Base64 source"


def decode_base64(value: str) -> bytes:
    if not value or len(value) > MAX_BYTES:
        raise ValueError(INVALID_ENCODING)
    try:
        normalized = value.replace("-", "+").replace("_", "/")
        return base64.b64decode(normalized + "=" * (-len(value) % 4), validate=True)
    except ValueError:
        raise ValueError(INVALID_ENCODING) from None
