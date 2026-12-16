"""Synthetic inputs verify source/proxy distinction and bounded lossless normalization."""

import base64
import json
from urllib.parse import unquote

import pytest

from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.external_sources.parsing import INVALID_INPUT, connection_lines
from sui_bot.external_sources.uris import INVALID_URI, connection_uri
from sui_bot.external_sources.urls import INVALID_URL, feed_url, is_feed_input, public_address

IDENTITY = "00000000-0000-4000-8000-000000000000"
VLESS = "vless://" + IDENTITY + "@vpn.example.test:443?security=tls#Example"
PROXY = "http://demo:example@proxy.example.test:8080#Example"


def encoded(value):
    return base64.urlsafe_b64encode(value).decode().rstrip("=")


@pytest.mark.parametrize(
    "value",
    [
        "https://feeds.example.test/list",
        "https://feeds.example.test:8443/list?key=example",
        "http://127.0.0.1:18080/example.txt",
    ],
)
def test_feed_urls_preserve_exact_values_without_fetching(value):
    assert feed_url(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "http://feeds.example.test/list",
        "http://localhost:18080/example.txt",
        "http://127.0.0.2:18080/example.txt",
        "http://127.0.0.1/example.txt",
        "http://127.0.0.1:18080/",
        "http://127.0.0.1:18080//other",
        "http://127.0.0.1:0/example.txt",
        "http://127.0.0.1:65536/example.txt",
        "https://localhost/example.txt",
        "https://localhost./example.txt",
        "https://example/example.txt",
        "https://127.0.0.1/example.txt",
        "https://192.0.2.1/example.txt",
        "https://[::1]/example.txt",
        "https://demo:example@feeds.example.test/list",
        "https://feeds.example.test/list#",
        "https://feeds.example.test/list#example",
        "https://feeds.example.test/a b",
        "https://feeds.example.test/a\x85b",
        "https://feeds.example.test/" + "x" * 8192,
    ],
)
def test_feed_rejections_do_not_expose_secret_source_values(value):
    with pytest.raises(ValueError) as failure:
        feed_url(value)
    assert str(failure.value) == INVALID_URL


@pytest.mark.parametrize(
    "value,expected",
    [
        ("https://feeds.example.test/list", True),
        ("http://127.0.0.1:18080/example.txt", True),
        ("https://feeds.example.test", True),
        ("http://proxy.example.test:8080", False),
        ("https://proxy.example.test:8443", False),
        (PROXY, False),
        ("https://proxy.example.test:8443#Example", False),
        (VLESS, False),
        (VLESS + "\n" + PROXY, False),
        ("https://[bad", False),
    ],
)
def test_external_link_feed_detection_never_fetches_proxy_credentials(value, expected):
    assert is_feed_input(value) is expected


@pytest.mark.parametrize(
    "value",
    ["127.0.0.1", "192.0.2.1", "198.51.100.1", "203.0.113.1", "::1", "2001:db8::1", "0.0.0.0"],
)
def test_nonpublic_numeric_destinations_fail_the_resolution_policy(value):
    assert not public_address(value)


@pytest.mark.parametrize("scheme", ["http", "https", "socks5"])
def test_proxy_credentials_query_and_encoded_label_remain_exact(scheme):
    value = (
        scheme
        + "://de%3Amo:p%40ss@proxy.example.test:8080?sni=proxy.example.test#%F0%9F%87%B3%F0%9F%87%B1%20Example"
    )
    assert connection_uri(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "http://proxy.example.test",
        "http://proxy.example.test:0",
        "http://proxy.example.test:65536",
        "http://demo:example@proxy.example.test:8080/",
        "https://proxy.example.test:8443/path",
        "socks5://proxy.example.test:1080/",
        "http://de%mo:example@proxy.example.test:8080",
        "http://demo:example@proxy.example.test:8080#Raw space",
        "vless://invalid@vpn.example.test:443",
        "tuic://" + IDENTITY + "@vpn.example.test:443",
        "trojan://vpn.example.test:443",
        "file:///tmp/example",
        "vmess://invalid-base64",
        "ss://invalid-base64",
        "ss://bad@proxy.example.test:8388",
    ],
)
def test_invalid_keys_fail_with_one_redacted_error(value):
    with pytest.raises(ValueError) as failure:
        connection_uri(value)
    assert str(failure.value) == INVALID_URI


@pytest.mark.parametrize("scheme", ["vless", "trojan", "hysteria2", "hy2", "tuic"])
def test_existing_vpn_key_families_and_opaque_protocol_options_are_preserved(scheme):
    auth = IDENTITY if scheme in {"vless", "tuic"} else "example"
    if scheme == "tuic":
        auth += ":example"
    value = (
        scheme + "://" + auth + "@vpn.example.test:443?security=example&transport=example#Example"
    )
    assert connection_uri(value) == value


@pytest.mark.parametrize("port", [443, "443"])
def test_vmess_urlsafe_unpadded_input_keeps_json_and_fragment(port):
    value = {"add": "vpn.example.test", "port": port, "id": IDENTITY, "ps": "Example"}
    raw = json.dumps(value, separators=(",", ":")).encode()
    result = connection_uri("vmess://" + encoded(raw) + "#Example")
    body, fragment = result.removeprefix("vmess://").split("#", 1)
    assert json.loads(base64.b64decode(body, validate=True)) == value
    assert fragment == "Example"
    assert "/" not in body


def test_vmess_authority_slash_is_normalized_without_changing_unicode_or_question_mark():
    value = {"add": "vpn.example.test", "port": 443, "id": IDENTITY, "ps": "\uffff?"}
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    original = base64.b64encode(raw).decode()
    assert "/" in original
    result = connection_uri("vmess://" + original + "#Example")
    body = result.removeprefix("vmess://").split("#", 1)[0]
    assert "/" not in body
    assert json.loads(base64.b64decode(body, validate=True)) == value


def test_numeric_https_destination_delegates_to_the_public_address_policy(monkeypatch):
    observed = []

    def classified_public(value):
        observed.append(value)
        return True

    monkeypatch.setattr("sui_bot.external_sources.urls.public_address", classified_public)
    # The policy is controlled here; real documentation addresses remain rejected above.
    source = "https://192.0.2.1/example.txt"
    assert feed_url(source) == source
    assert observed == ["192.0.2.1"]


@pytest.mark.parametrize("port", [True, 1.5, "443.0", -1, 65536])
def test_vmess_port_never_coerces_boolean_or_fractional_values(port):
    payload = encoded(
        json.dumps({"add": "vpn.example.test", "port": port, "id": IDENTITY}).encode()
    )
    with pytest.raises(ValueError):
        connection_uri("vmess://" + payload)


@pytest.mark.parametrize("full", [False, True])
def test_shadowsocks_both_legacy_base64_forms_preserve_endpoint_plugin_and_label(full):
    credentials = "aes-256-gcm:example"
    endpoint = "proxy.example.test:8388"
    payload = (
        encoded((credentials + "@" + endpoint).encode())
        if full
        else encoded(credentials.encode()) + "@" + endpoint
    )
    result = connection_uri("ss://" + payload + "?plugin=example#Example")
    body = result.removeprefix("ss://").split("?", 1)[0]
    userinfo, host = body.split("@", 1)
    assert base64.b64decode(unquote(userinfo), validate=True).decode() == credentials
    assert host == endpoint
    assert result.endswith("?plugin=example#Example")


@pytest.mark.parametrize("as_base64", [False, True])
def test_utf8_bom_comments_base64_and_dedup_keep_original_order(as_base64):
    text = "\ufeff# Example source\n\n" + VLESS + "\n" + PROXY + "\n" + VLESS + "\n"
    raw = text.encode()
    if as_base64:
        raw = encoded(raw).encode()
    assert connection_lines(raw) == (VLESS, PROXY)


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\xff",
        b"not-a-key",
        b"# Only a comment",
        b"x" * (MAX_BYTES + 1),
        (VLESS + "\n") * 1001,
        VLESS + "\ninvalid-key",
        None,
    ],
)
def test_invalid_or_over_limit_source_never_returns_a_partial_set(raw):
    with pytest.raises(ValueError) as failure:
        connection_lines(raw)
    assert str(failure.value) == INVALID_INPUT


def test_source_row_limit_is_checked_before_deduplication():
    assert connection_lines((VLESS + "\n") * 1000) == (VLESS,)
    with pytest.raises(ValueError):
        connection_lines((VLESS + "\n") * 1001)
