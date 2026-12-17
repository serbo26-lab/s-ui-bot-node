"""One text/TXT preparation path distinguishes individual keys from feed URLs."""

from collections.abc import Callable
from datetime import datetime

from sui_bot.external_sources.checks import (
    Downloader,
    SubscriptionValidator,
    expanded_links,
    native_check,
)
from sui_bot.external_sources.encoding import MAX_BYTES
from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError, fetch
from sui_bot.external_sources.models import (
    Delivery,
    Kind,
    Link,
    LinkKind,
    PreparedSource,
    SourceInput,
)
from sui_bot.external_sources.parsing import connection_lines
from sui_bot.external_sources.urls import feed_url, is_feed_input


async def prepare(
    name: str,
    raw: bytes | str,
    delivery: Delivery,
    *,
    clock: Callable[[], datetime],
    download: Downloader = fetch,
    validate_subscription: SubscriptionValidator | None = None,
) -> PreparedSource:
    try:
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        if not isinstance(data, bytes) or not 1 <= len(data) <= MAX_BYTES:
            raise ValueError("Invalid source input size")
        text = data.decode("utf-8-sig").strip()
        url = None
        links: tuple[Link, ...]
        if delivery == Delivery.SUB:
            url = feed_url(text)
            await native_check(url, validate_subscription)
            links = (Link(type=LinkKind.SUB, uri=url),)
        elif is_feed_input(text):
            url = feed_url(text)
            links = await expanded_links(url, download)
        else:
            links = tuple(Link(type=LinkKind.EXTERNAL, uri=uri) for uri in connection_lines(data))
        value = SourceInput(
            name=name,
            kind=Kind.URL if url else Kind.TEXT,
            delivery=delivery,
            source_url=url,
            links=links,
        )
    except ValueError:
        raise SourceFetchError(FetchProblem.CONTENT) from None
    return PreparedSource(value, clock())
