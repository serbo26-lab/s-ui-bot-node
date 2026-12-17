"""Source checks never hold SQL locks during a download or modify panel clients."""

from collections.abc import Awaitable, Callable
from datetime import datetime

from sui_bot.external_sources.fetch import FetchProblem, SourceFetchError, fetch
from sui_bot.external_sources.models import Delivery, Kind, Link, LinkKind, SourceUnavailable
from sui_bot.external_sources.parsing import connection_lines
from sui_bot.external_sources.repository import SourceCatalog

type Downloader = Callable[[str], Awaitable[bytes]]


async def check(
    catalog: SourceCatalog,
    identifier: int,
    *,
    clock: Callable[[], datetime],
    download: Downloader = fetch,
) -> FetchProblem | None:
    current = await catalog.get(identifier)
    value = current.value
    if value is None:
        raise SourceUnavailable()
    links: tuple[Link, ...] | None = value.links
    problem = None
    if value.kind == Kind.URL:
        assert value.source_url is not None
        try:
            content = connection_lines(await download(value.source_url))
            if value.delivery == Delivery.LINKS:
                links = tuple(Link(type=LinkKind.EXTERNAL, uri=uri) for uri in content)
        except SourceFetchError as error:
            links, problem = None, error.problem
        except ValueError:
            links, problem = None, FetchProblem.CONTENT
    accepted = await catalog.checked(identifier, links, revision=current.revision, now=clock())
    if not accepted and problem is None:
        return FetchProblem.TOO_LARGE
    return problem
