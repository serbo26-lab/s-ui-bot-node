"""Read-only projection over an isolated copy. No URIs or client identities in output."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.impact import AudienceReads, version
from sui_bot.external_sources.models import SourceUnavailable
from sui_bot.external_sources.projection import effective_links, merge, owned
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import LinkedClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients
from sui_bot.trials.reading import TrialReads


class LinkedInventory(NativeSubscriptions, Protocol):
    async def linked_client(self, client_id: int) -> LinkedClient: ...


@dataclass(frozen=True)
class Projection:
    eligible: int
    differences: int
    preserved_rows: int
    marked_rows: int
    coincident_rows: int
    unapproved_source_ids: tuple[int, ...]


def identity(card: NativeClientSummary) -> tuple[object, ...]:
    return (*version(card), card.group)


def link_digest(card: LinkedClient) -> bytes:
    # Preserve row order and all manual fields without collecting the URIs.
    return hashlib.sha256(json.dumps(card.links, sort_keys=True).encode()).digest()


async def verify_links(
    panel: LinkedInventory,
    inventory: dict[int, tuple[object, ...]],
    observed: dict[int, bytes],
) -> None:
    for client_id, digest in observed.items():
        current = await panel.linked_client(client_id)
        if identity(current) != inventory[client_id] or link_digest(current) != digest:
            raise SourceUnavailable()


async def preview(
    db: Database, panel: LinkedInventory, key: str, now: datetime, trust: SourceTrust
) -> Projection:
    audience = AudienceReads(panel, CatalogMarkers(db), TrialReads(db, panel, key))
    sources = SourceCatalog(db)
    catalog = await sources.read()
    inventory = {row.id: identity(row) for row in await observe_clients(panel)}
    observed: dict[int, bytes] = {}
    clients = await audience.read(now=now, include_inactive=True)
    changed = retained = marked = coincident = 0
    for target in clients:
        card = await panel.linked_client(target.client_id)
        if identity(card) != inventory.get(target.client_id):
            raise SourceUnavailable()
        observed[target.client_id] = link_digest(card)
        desired = effective_links(
            catalog, target, trust, enabled=card.enable, expiry=card.expiry, now=now
        )
        proposed = (
            merge(card.links, desired)
            if catalog.sources or catalog.revision != 1
            else tuple(card.links)
        )
        keep = sum(not owned(link) for link in card.links)
        marked += len(card.links) - keep
        retained += keep
        coincident += (
            keep + len(desired) - len(proposed) if catalog.sources or catalog.revision != 1 else 0
        )
        changed += int(tuple(card.links) != proposed)
    await verify_links(panel, inventory, observed)
    if (
        await sources.read() != catalog
        or await audience.read(now=now, include_inactive=True) != clients
    ):
        raise SourceUnavailable()
    excluded = tuple(
        source.id
        for source in catalog.sources
        if source.value
        and source.value.enabled
        and any(
            link.type == "sub" and not trust.allows_native(link.uri) for link in source.value.links
        )
    )
    return Projection(len(clients), changed, retained, marked, coincident, excluded)
