"""Source checks never hold SQL locks during a download or modify panel clients."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError, fetch
from sui_bot.external_sources.models import (
    Delivery,
    Kind,
    Link,
    LinkKind,
    SourceConflict,
    SourceInput,
    SourceUnavailable,
)
from sui_bot.external_sources.parsing import connection_lines
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.integrations.panel.errors import PanelError

type Downloader = Callable[[str], Awaitable[bytes]]
type SubscriptionValidator = Callable[[str], Awaitable[int]]


async def expanded_links(url: str, download: Downloader) -> tuple[Link, ...]:
    return tuple(
        Link(type=LinkKind.EXTERNAL, uri=uri) for uri in connection_lines(await download(url))
    )


async def native_check(url: str, validate: SubscriptionValidator | None) -> None:
    if validate is None:
        raise SourceUnavailable()
    await validate(url)


async def checked_links(
    value: SourceInput, download: Downloader, validate: SubscriptionValidator | None
) -> tuple[Link, ...]:
    if value.kind == Kind.TEXT:
        return value.links
    assert value.source_url is not None
    if value.delivery == Delivery.SUB:
        await native_check(value.source_url, validate)
        return value.links
    return await expanded_links(value.source_url, download)


async def check(
    catalog: SourceCatalog,
    identifier: int,
    *,
    clock: Callable[[], datetime],
    download: Downloader = fetch,
    validate_subscription: SubscriptionValidator | None = None,
    expected_revision: int | None = None,
) -> FetchProblem | None:
    current = await catalog.get(identifier)
    if expected_revision is not None and current.revision != expected_revision:
        raise SourceConflict()
    value = current.value
    if value is None:
        raise SourceUnavailable()
    links: tuple[Link, ...] | None = None
    problem = None
    try:
        links = await checked_links(value, download, validate_subscription)
    except SourceFetchError as error:
        problem = error.problem
    except ValueError:
        problem = FetchProblem.CONTENT
    except PanelError:
        problem = FetchProblem.NETWORK
    accepted = await catalog.checked(identifier, links, revision=current.revision, now=clock())
    if not accepted and problem is None:
        return FetchProblem.TOO_LARGE
    return problem
