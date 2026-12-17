"""Bounded feed downloads use verified TLS and the resolver's validated answers."""

import socket
import zlib
from enum import StrEnum

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import DefaultResolver

from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.external_sources.urls import feed_url, public_address

CHUNK_BYTES = 16 * 1024
TOTAL_SECONDS = 18


class FetchProblem(StrEnum):
    URL = "url"
    NETWORK = "network"
    RESPONSE = "response"
    TOO_LARGE = "too_large"
    CONTENT = "content"


class SourceFetchError(RuntimeError):
    def __init__(self, problem: FetchProblem) -> None:
        self.problem = problem
        super().__init__(f"External source check failed: {problem}")


class PublicResolver(AbstractResolver):
    def __init__(self, resolver: AbstractResolver) -> None:
        self.resolver = resolver

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        answers = await self.resolver.resolve(host, port, family)
        if not answers or any(not public_address(answer["host"]) for answer in answers):
            raise OSError("External source DNS did not return exclusively public addresses")
        return answers

    async def close(self) -> None:
        await self.resolver.close()


def decoded_bytes(content: bytes, encoding: str) -> bytes:
    if encoding == "identity":
        return content
    windows = (31,) if encoding == "gzip" else (15, -15)
    for window in windows:
        decoder = zlib.decompressobj(window)
        try:
            decoded = decoder.decompress(content, MAX_BYTES + 1)
        except zlib.error:
            if window == 15:
                continue  # Some HTTP feeds use headerless DEFLATE.
            raise SourceFetchError(FetchProblem.CONTENT) from None
        if len(decoded) > MAX_BYTES or decoder.unconsumed_tail:
            raise SourceFetchError(FetchProblem.TOO_LARGE)
        if not decoder.eof or decoder.unused_data:
            raise SourceFetchError(FetchProblem.CONTENT)
        return decoded
    raise SourceFetchError(FetchProblem.CONTENT)


async def response_bytes(response: aiohttp.ClientResponse) -> bytes:
    if response.status != 200:
        raise SourceFetchError(FetchProblem.RESPONSE)
    if response.content_length is not None and response.content_length > MAX_BYTES:
        raise SourceFetchError(FetchProblem.TOO_LARGE)
    encoding = response.headers.get("Content-Encoding", "identity").lower()
    if encoding not in {
        "identity",
        "gzip",
        "deflate",
    }:
        raise SourceFetchError(FetchProblem.RESPONSE)
    content = bytearray()
    async for chunk in response.content.iter_chunked(CHUNK_BYTES):
        if len(content) + len(chunk) > MAX_BYTES:
            raise SourceFetchError(FetchProblem.TOO_LARGE)
        content.extend(chunk)
    return decoded_bytes(bytes(content), encoding)


async def fetch(url: str) -> bytes:
    try:
        feed_url(url)
    except ValueError:
        raise SourceFetchError(FetchProblem.URL) from None
    resolver = PublicResolver(DefaultResolver())
    try:
        async with (
            aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=True, resolver=resolver, limit=1),
                timeout=aiohttp.ClientTimeout(total=TOTAL_SECONDS),
                trust_env=False,
                auto_decompress=False,
                read_bufsize=CHUNK_BYTES,
                headers={"Accept": "text/plain", "Accept-Encoding": "gzip, deflate"},
            ) as session,
            session.get(url, allow_redirects=False) as response,
        ):
            return await response_bytes(response)
    except aiohttp.ClientError, OSError, TimeoutError, ValueError:
        raise SourceFetchError(FetchProblem.NETWORK) from None
    finally:
        await resolver.close()
