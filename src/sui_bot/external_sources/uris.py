"""Normalize only catalog-owned keys; manual native links are never reparsed."""

import base64
import json
import re
from urllib.parse import quote, unquote, urlsplit
from uuid import UUID

from sui_bot.external_sources.encoding import decode_base64
from sui_bot.external_sources.urls import visible_token

PROXY_SCHEMES = frozenset({"http", "https", "socks5"})
SCHEMES = PROXY_SCHEMES | {"vless", "vmess", "trojan", "ss", "hysteria2", "hy2", "tuic"}
INVALID_URI = "An external connection key has an invalid endpoint or authorization"


def vmess(payload: str) -> str:
    encoded, separator, fragment = payload.partition("#")
    decoded = decode_base64(encoded)
    data = json.loads(decoded)
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("add"), str)
        or not data["add"].strip()
    ):
        raise ValueError(INVALID_URI)
    port = data.get("port")
    if type(port) is not int and not (
        isinstance(port, str) and port.isascii() and port.isdecimal()
    ):
        raise ValueError(INVALID_URI)
    if not 1 <= int(port) <= 65535:
        raise ValueError(INVALID_URI)
    UUID(str(data.get("id", "")))
    canonical = base64.b64encode(decoded).decode("ascii")
    if "/" in canonical:
        # Existing native URL parsing takes the Base64 authority, not its path.
        text = json.dumps(data, ensure_ascii=True, separators=(",", ":")).replace("?", r"\u003f")
        canonical = base64.b64encode(text.encode("ascii")).decode("ascii")
        if "/" in canonical:
            raise ValueError(INVALID_URI)
    return canonical + separator + fragment


def shadowsocks(payload: str) -> str:
    body, fragment_separator, fragment = payload.partition("#")
    body, query_separator, query = body.partition("?")
    if "@" not in body:
        userinfo, separator, endpoint = decode_base64(body).decode("utf-8").rpartition("@")
    else:
        userinfo, separator, endpoint = body.rpartition("@")
        userinfo = unquote(userinfo, errors="strict")
        if ":" not in userinfo:
            userinfo = decode_base64(userinfo).decode("utf-8")
    if not separator or ":" not in userinfo or not endpoint:
        raise ValueError(INVALID_URI)
    userinfo = quote(base64.b64encode(userinfo.encode("utf-8")).decode("ascii"), safe="")
    return userinfo + "@" + endpoint + query_separator + query + fragment_separator + fragment


def endpoint(value: str, scheme: str) -> None:
    parsed = urlsplit(value)
    if not parsed.hostname or parsed.port is None or not 1 <= parsed.port <= 65535:
        raise ValueError(INVALID_URI)
    if scheme in PROXY_SCHEMES:
        userinfo, separator, _ = parsed.netloc.rpartition("@")
        if (
            parsed.path
            or "\\" in parsed.hostname
            or "%" in parsed.hostname
            or (separator and not re.fullmatch(r"[A-Za-z0-9._~!$&'()*+,;=:%@-]*", userinfo))
        ):
            raise ValueError(INVALID_URI)
    elif not parsed.username:
        raise ValueError(INVALID_URI)
    if scheme in {"vless", "tuic"}:
        UUID(unquote(parsed.username or "", errors="strict"))
    if scheme == "tuic" and not parsed.password:
        raise ValueError(INVALID_URI)


def connection_uri(value: str) -> str:
    try:
        if not visible_token(value) or re.search(r"%(?![0-9a-fA-F]{2})", value):
            raise ValueError(INVALID_URI)
        scheme, separator, payload = value.partition("://")
        scheme = scheme.lower()
        if not separator or scheme not in SCHEMES or not payload:
            raise ValueError(INVALID_URI)
        if scheme == "vmess":
            payload = vmess(payload)
        elif scheme == "ss":
            payload = shadowsocks(payload)
        normalized = scheme + "://" + payload
        if not visible_token(normalized):
            raise ValueError(INVALID_URI)
        if scheme != "vmess":
            endpoint(normalized, scheme)
        return normalized
    except ValueError, TypeError, RecursionError:
        raise ValueError(INVALID_URI) from None
