"""Creation and input replacement share bounded text/TXT and native feed checks."""

import base64
from datetime import timedelta

import pytest

from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError
from sui_bot.external_sources.models import (
    Assignment,
    Delivery,
    Kind,
    Link,
    LinkKind,
    SourceConflict,
)
from sui_bot.external_sources.preparation import prepare
from tests.test_external_source_catalog import NOW
from tests.test_external_source_catalog import catalog as catalog
from tests.test_external_source_input import PROXY, VLESS


async def forbidden(url):
    pytest.fail("Individual keys must never be downloaded")


@pytest.mark.parametrize(
    "raw",
    [
        VLESS,
        VLESS.encode(),
        ("\ufeff" + VLESS).encode(),
        base64.b64encode(VLESS.encode()),
        PROXY,
        "https://proxy.example.test:8443#Example",
    ],
)
async def test_literal_text_and_document_bytes_preserve_origin_without_download(raw):
    prepared = await prepare("Example", raw, Delivery.LINKS, clock=lambda: NOW, download=forbidden)
    value = prepared.value
    assert value.kind == Kind.TEXT
    assert value.source_url is None
    assert prepared.checked_at == NOW
    assert len(value.links) == 1
    assert value.links[0].type == LinkKind.EXTERNAL
    assert "example.test" not in repr(prepared)


async def test_single_feed_url_in_txt_expands_only_in_link_delivery():
    url = "http://127.0.0.1:18080/example.txt"
    calls = []

    async def download(value):
        calls.append(value)
        return (VLESS + "\n" + PROXY).encode()

    prepared = await prepare(
        "Example", ("\ufeff" + url).encode(), Delivery.LINKS, clock=lambda: NOW, download=download
    )
    assert prepared.value.kind == Kind.URL
    assert prepared.value.source_url == url
    assert [row.uri for row in prepared.value.links] == [VLESS, PROXY]
    assert calls == [url]


async def test_native_subscription_keeps_one_url_and_uses_panel_converter_only():
    url = "http://127.0.0.1:18080/example.txt"
    calls = []

    async def native(value):
        calls.append(value)
        return 2

    prepared = await prepare(
        "Example",
        url,
        Delivery.SUB,
        clock=lambda: NOW,
        download=forbidden,
        validate_subscription=native,
    )
    assert prepared.value.links == (Link(type=LinkKind.SUB, uri=url),)
    assert calls == [url]


@pytest.mark.parametrize(
    "raw", [b"", b"\xff", b"x" * (256 * 1024 + 1), "invalid", VLESS + "\ninvalid"]
)
async def test_invalid_or_partial_input_never_produces_a_prepared_source(raw):
    with pytest.raises(SourceFetchError) as failure:
        await prepare("Example", raw, Delivery.LINKS, clock=lambda: NOW, download=forbidden)
    assert failure.value.problem == FetchProblem.CONTENT


async def test_prepared_creation_and_replacement_commit_check_with_content_and_preserve_assignment(
    catalog,
):
    first = await prepare("Example", VLESS, Delivery.LINKS, clock=lambda: NOW)
    identifier = await catalog.add_prepared(first, revision=1, now=NOW)
    source = await catalog.get(identifier)
    assert source.check_ok
    assert source.checked_at == NOW
    assert source.value.assignment == Assignment()
    assignment = Assignment(trial=True, offer_keys=("sample",))
    await catalog.edit(
        identifier,
        source.value.model_copy(update={"enabled": False, "assignment": assignment}),
        revision=2,
        now=NOW,
    )
    second = await prepare(
        "Changed", PROXY, Delivery.LINKS, clock=lambda: NOW + timedelta(seconds=1)
    )
    await catalog.replace_prepared(identifier, second, revision=3, now=NOW + timedelta(seconds=2))
    result = await catalog.get(identifier)
    assert result.id == identifier
    assert not result.value.enabled
    assert result.value.assignment == assignment
    assert result.value.name == "Changed"
    assert result.value.links[0].uri == PROXY
    assert result.check_ok
    assert result.checked_at == second.checked_at
    before = await catalog.read()
    with pytest.raises(SourceConflict):
        await catalog.replace_prepared(identifier, first, revision=3, now=NOW)
    assert await catalog.read() == before
