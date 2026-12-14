"""Shared HTTPS authority validation; integration-specific paths remain separate."""

from urllib.parse import urlsplit

import httpx


def https_url(value: str) -> httpx.URL:
    error = "A valid HTTPS URL without embedded credentials or fragment is required"
    if not value or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(error)
    try:
        parsed = urlsplit(value)
        url = httpx.URL(value)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port == 0
            or parsed.fragment
        ):
            raise ValueError(error)
    except ValueError, httpx.InvalidURL:
        raise ValueError(error) from None
    return url
