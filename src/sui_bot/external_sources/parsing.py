"""Bounded UTF-8/TXT/Base64 input fails as a whole; no destination is fetched."""

from sui_bot.external_sources.encoding import MAX_BYTES, decode_base64
from sui_bot.external_sources.uris import connection_uri

MAX_LINKS = 1000
INVALID_INPUT = "An external source needs 1 to 1000 valid connection keys within 256 KiB"


def connection_lines(raw: bytes | str) -> tuple[str, ...]:
    try:
        if not isinstance(raw, (bytes, str)):
            raise ValueError(INVALID_INPUT)
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        if not data or len(data) > MAX_BYTES:
            raise ValueError(INVALID_INPUT)
        text = data.decode("utf-8-sig").strip()
        if "://" not in text:
            text = decode_base64("".join(text.split())).decode("utf-8-sig").strip()
        lines = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        if not 1 <= len(lines) <= MAX_LINKS:
            raise ValueError(INVALID_INPUT)
        return tuple(dict.fromkeys(connection_uri(line) for line in lines))
    except ValueError, TypeError, RecursionError:
        raise ValueError(INVALID_INPUT) from None
