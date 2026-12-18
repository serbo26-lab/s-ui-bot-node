"""Local HTTP exercises limits, compression, redirects, deadlines and cancellation."""

import asyncio
import gzip
import socket
import ssl
import zlib
from contextlib import asynccontextmanager

import aiohttp
import pytest
from aiohttp import web
from aiohttp.abc import AbstractResolver, ResolveResult

from sui_bot.external_sources import fetch as transport
from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.external_sources.fetch import FetchProblem, PublicResolver, SourceFetchError, fetch
from tests.test_external_source_input import VLESS


@pytest.fixture
def serve(unused_tcp_port_factory):
    @asynccontextmanager
    async def open_server(handler):
        app = web.Application()
        app.router.add_get("/{path:.*}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        port = unused_tcp_port_factory()
        try:
            await web.TCPSite(runner, "127.0.0.1", port).start()
            yield f"http://127.0.0.1:{port}/example.txt"
        finally:
            await runner.cleanup()

    return open_server


class Resolver(AbstractResolver):
    def __init__(self, hosts):
        self.hosts, self.calls, self.closed = hosts, [], False

    async def resolve(self, host, port=0, family=socket.AF_INET):
        self.calls.append((host, port, family))
        return [
            ResolveResult(
                hostname=host, host=value, port=port, family=socket.AF_INET, proto=0, flags=0
            )
            for value in self.hosts
        ]

    async def close(self):
        self.closed = True


async def test_loopback_stream_preserves_bytes_and_ignores_environment_proxy(serve, monkeypatch):
    seen = []

    async def handle(request):
        seen.append((request.path_qs, request.headers["Accept-Encoding"]))
        response = web.StreamResponse()
        await response.prepare(request)
        await response.write(VLESS[:25].encode())
        await response.write(VLESS[25:].encode())
        return response

    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.test:8080")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.test:8080")
    monkeypatch.setenv("NO_PROXY", "")
    async with serve(handle) as url:
        assert await fetch(url + "?key=example") == VLESS.encode()
    assert seen == [("/example.txt?key=example", "gzip, deflate")]


@pytest.mark.parametrize("status", [204, 301, 302, 307, 401, 404, 500])
async def test_non_success_or_redirect_is_not_followed_or_reported_as_empty(serve, status):
    paths = []

    async def handle(request):
        paths.append(request.path)
        return web.Response(status=status, headers={"Location": "/secret"}, text=VLESS)

    async with serve(handle) as url:
        with pytest.raises(SourceFetchError) as failure:
            await fetch(url + "?private=example")
        assert failure.value.problem == FetchProblem.RESPONSE
        assert url not in str(failure.value)
    assert paths == ["/example.txt"]


@pytest.mark.parametrize("compressed", [False, True])
async def test_decoded_response_limit_applies_to_chunked_and_compressed_bodies(serve, compressed):
    body = b"x" * (MAX_BYTES + 1)
    wire = gzip.compress(body) if compressed else body

    async def handle(request):
        response = web.StreamResponse(headers={"Content-Encoding": "gzip"} if compressed else {})
        await response.prepare(request)
        await response.write(wire)
        return response

    async with serve(handle) as url:
        with pytest.raises(SourceFetchError) as failure:
            await fetch(url)
    assert failure.value.problem == FetchProblem.TOO_LARGE


async def test_gzip_feed_is_supported_and_declared_oversize_is_rejected(serve):
    body = VLESS.encode()

    async def compressed(request):
        return web.Response(body=gzip.compress(body), headers={"Content-Encoding": "gzip"})

    async with serve(compressed) as url:
        assert await fetch(url) == body

    async def oversized(request):
        return web.Response(body=b"x" * (MAX_BYTES + 1))

    async with serve(oversized) as url:
        with pytest.raises(SourceFetchError) as failure:
            await fetch(url)
        assert failure.value.problem == FetchProblem.TOO_LARGE


@pytest.mark.parametrize("window", [15, -15])
async def test_deflate_and_headerless_deflate_preserve_feed_bytes(serve, window):
    encoder = zlib.compressobj(wbits=window)
    wire = encoder.compress(VLESS.encode()) + encoder.flush()

    async def handle(request):
        return web.Response(body=wire, headers={"Content-Encoding": "deflate"})

    async with serve(handle) as url:
        assert await fetch(url) == VLESS.encode()


async def test_truncated_gzip_and_oversized_encoded_stream_fail_without_parsing(serve):
    async def truncated(request):
        return web.Response(
            body=gzip.compress(VLESS.encode())[:-4], headers={"Content-Encoding": "gzip"}
        )

    async with serve(truncated) as url:
        with pytest.raises(SourceFetchError) as failure:
            await fetch(url)
        assert failure.value.problem == FetchProblem.CONTENT

    async def oversized(request):
        response = web.StreamResponse(headers={"Content-Encoding": "gzip"})
        await response.prepare(request)
        # A wire-size violation is rejected before attempting decompression.
        await response.write(b"x" * (MAX_BYTES + 1))
        return response

    async with serve(oversized) as url:
        with pytest.raises(SourceFetchError) as failure:
            await fetch(url)
        assert failure.value.problem == FetchProblem.TOO_LARGE


@pytest.mark.parametrize("encoding", ["gzip", "br"])
async def test_malformed_or_unsupported_compression_is_not_a_valid_feed(serve, encoding):
    async def handle(request):
        return web.Response(body=b"not compressed", headers={"Content-Encoding": encoding})

    async with serve(handle) as url:
        with pytest.raises(SourceFetchError):
            await fetch(url)


@pytest.mark.parametrize("cancel", [False, True])
async def test_deadline_and_cancellation_stop_a_waiting_request(serve, monkeypatch, cancel):
    entered, finish = asyncio.Event(), asyncio.Event()

    async def handle(request):
        entered.set()
        await finish.wait()
        return web.Response(text=VLESS)

    if not cancel:
        monkeypatch.setattr(transport, "TOTAL_SECONDS", 0.05)
    async with serve(handle) as url:
        task = asyncio.create_task(fetch(url))
        try:
            await asyncio.wait_for(entered.wait(), 2)
            if cancel:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                with pytest.raises(SourceFetchError) as failure:
                    await task
                assert failure.value.problem == FetchProblem.NETWORK
        finally:
            finish.set()


@pytest.mark.parametrize("hosts", [[], ["127.0.0.1"], ["::1"], ["192.0.2.1", "127.0.0.1"]])
async def test_entire_nonpublic_dns_answer_is_rejected_before_connection(hosts):
    delegated = Resolver(hosts)
    resolver = PublicResolver(delegated)
    try:
        with pytest.raises(OSError):
            await resolver.resolve("feeds.example.test", 443)
    finally:
        await resolver.close()
    assert delegated.calls == [("feeds.example.test", 443, socket.AF_INET)]
    assert delegated.closed


async def test_validated_answer_is_returned_directly_and_mixed_answer_is_rejected(monkeypatch):
    # Reserved documentation addresses stand in for the predicate's accepted answers.
    validated = []

    def policy(address):
        validated.append(address)
        return address == "192.0.2.1"

    monkeypatch.setattr(transport, "public_address", policy)
    delegated = Resolver(["192.0.2.1"])
    resolver = PublicResolver(delegated)
    answers = await resolver.resolve("feeds.example.test", 443)
    assert answers[0]["host"] == "192.0.2.1"
    assert validated == ["192.0.2.1"]
    assert len(delegated.calls) == 1
    delegated.hosts.append("127.0.0.1")
    with pytest.raises(OSError):
        await resolver.resolve("feeds.example.test", 443)
    await resolver.close()


async def test_https_private_dns_fails_closed_and_closes_resolver(monkeypatch):
    delegated = Resolver(["127.0.0.1"])
    monkeypatch.setattr(transport, "DefaultResolver", lambda: delegated)
    with pytest.raises(SourceFetchError) as failure:
        await fetch("https://feeds.example.test/example.txt?private=example")
    assert failure.value.problem == FetchProblem.NETWORK
    assert str(failure.value) == "External source check failed: network"
    assert len(delegated.calls) == 1
    assert delegated.closed


async def test_connector_uses_verified_tls_and_invalid_url_never_opens_session(serve, monkeypatch):
    connectors = []
    original = aiohttp.TCPConnector

    def connector(**kwargs):
        connectors.append(kwargs)
        result = original(**kwargs)
        # Inspect the actual SSL context selected by aiohttp for HTTPS requests.
        request = aiohttp.ClientRequest(
            "GET", aiohttp.client_reqrep.URL("https://feeds.example.test")
        )
        context = result._get_ssl_context(request)
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context.check_hostname
        return result

    monkeypatch.setattr(aiohttp, "TCPConnector", connector)
    with pytest.raises(SourceFetchError) as failure:
        await fetch("http://localhost:18080/example.txt")
    assert failure.value.problem == FetchProblem.URL
    assert not connectors

    async def handle(request):
        return web.Response(text=VLESS)

    async with serve(handle) as url:
        await fetch(url)
    assert len(connectors) == 1
    assert connectors[0]["ssl"] is True
