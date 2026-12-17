"""Feed URLs retain the existing explicit numeric-loopback HTTP exception."""

import ipaddress
import re
from urllib.parse import urlsplit

from sui_bot.integrations.urls import https_url

MAX_URI = 8192
INVALID_URL = "An external source requires a public HTTPS URL or an explicit local HTTP file URL"


def visible_token(value: str) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and len(value) <= MAX_URI
        and not any(char.isspace() or ord(char) < 33 or 127 <= ord(char) <= 159 for char in value)
    )


def public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    return address.is_global and not (
        address.is_multicast or address.is_reserved or address.is_unspecified
    )


def feed_url(value: str) -> str:
    try:
        if not visible_token(value) or "#" in value:
            raise ValueError(INVALID_URL)
        parsed = urlsplit(value)
        if not parsed.hostname or parsed.username is not None or parsed.password is not None:
            raise ValueError(INVALID_URL)
        port = parsed.port
        if parsed.scheme == "http":
            if not (
                re.fullmatch(r"127\.0\.0\.1:[0-9]{1,5}", parsed.netloc)
                and port is not None
                and 1 <= port <= 65535
                and parsed.path.startswith("/")
                and parsed.path != "/"
                and not parsed.path.startswith("//")
            ):
                raise ValueError(INVALID_URL)
        else:
            url = https_url(value)
            host = url.host.rstrip(".")
            if host.lower() in {"localhost", "localhost.localdomain"}:
                raise ValueError(INVALID_URL)
            try:
                ipaddress.ip_address(host)
            except ValueError:
                if "." not in host:
                    raise ValueError(INVALID_URL) from None
            else:
                if not public_address(host):
                    raise ValueError(INVALID_URL)
        return value
    except ValueError:
        raise ValueError(INVALID_URL) from None


def is_feed_input(value: str) -> bool:
    """Explicit pathless HTTP(S) ports are proxy URIs in External Link mode."""
    if len(value.splitlines()) != 1 or not value.lower().startswith(("https://", "http://")):
        return False
    try:
        parsed = urlsplit(value)
        if parsed.username is not None or parsed.password is not None or "#" in value:
            return False
        return bool(parsed.path) or parsed.port is None
    except ValueError:
        return False
