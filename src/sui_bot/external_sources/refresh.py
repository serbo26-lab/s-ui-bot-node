"""Bounded sequential refresh covers enabled expanded URL sources only."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sui_bot.external_sources.checks import Downloader, check
from sui_bot.external_sources.fetch import fetch
from sui_bot.external_sources.models import Delivery, Kind, SourceConflict, SourceUnavailable
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.storage.timestamps import EPOCH, to_timestamp

INTERVAL = timedelta(minutes=15)
BATCH_SIZE = 4


@dataclass(frozen=True)
class RefreshBatch:
    attempted: tuple[int, ...]
    failed: tuple[int, ...]
    skipped: tuple[int, ...]


async def refresh_due(
    catalog: SourceCatalog, *, clock: Callable[[], datetime], download: Downloader = fetch
) -> RefreshBatch:
    now = clock()
    to_timestamp(now)
    current = await catalog.read()
    due = tuple(
        source
        for source in current.sources
        if source.value is not None
        and source.value.enabled
        and source.value.kind == Kind.URL
        and source.value.delivery == Delivery.LINKS
        and (source.checked_at is None or source.checked_at <= now - INTERVAL)
    )
    selected = sorted(
        due,
        key=lambda source: (source.checked_at is not None, source.checked_at or EPOCH, source.id),
    )[:BATCH_SIZE]
    attempted, failed, skipped = [], [], []
    for source in selected:
        try:
            result = await check(
                catalog,
                source.id,
                clock=clock,
                download=download,
                expected_revision=source.revision,
            )
        except SourceConflict, SourceUnavailable:
            skipped.append(source.id)
            continue
        attempted.append(source.id)
        if result is not None:
            failed.append(source.id)
    return RefreshBatch(tuple(attempted), tuple(failed), tuple(skipped))
