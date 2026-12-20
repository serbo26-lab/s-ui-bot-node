"""Transaction-local source, offer revision and unchanged mapping checks."""

from datetime import datetime

import aiosqlite

from sui_bot.catalog import entries
from sui_bot.catalog.binding import store as binding_store
from sui_bot.catalog.binding.models import GroupBinding
from sui_bot.catalog.models import CatalogConflict, Offer, SaleState
from sui_bot.catalog.publication.models import PublicationUnavailable, VisibilityProposal
from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.navigation.models import NavigationUnavailable, View
from sui_bot.navigation.sources import require_current
from sui_bot.storage.timestamps import to_timestamp


async def source(
    connection: aiosqlite.Connection,
    origin: View,
    key: str,
    revision: int,
    target: SaleState,
    now: datetime,
) -> tuple[Offer, GroupBinding | None]:
    positive(revision)
    if not origin.requires_admin:
        raise NavigationUnavailable()
    await require_current(connection, origin, now=now)
    value = await entries.load(connection, key)
    if value.revision != revision or revision == SQLITE_INTEGER_MAX:
        raise CatalogConflict()
    binding = await binding_store.binding(connection, key)
    if target == SaleState.PUBLISHED and (
        binding is None
        or not any(period.available for period in value.periods)
        or any(period.enabled and not period.available for period in value.periods)
    ):
        raise PublicationUnavailable()
    return value, binding


async def require_proposal(
    connection: aiosqlite.Connection, origin: View, proposal: VisibilityProposal, now: datetime
) -> Offer:
    value, binding = await source(
        connection, origin, proposal.offer_key, proposal.base_revision, proposal.target, now
    )
    if value.state != proposal.previous or binding != proposal.binding:
        raise CatalogConflict()
    return value


async def apply(
    connection: aiosqlite.Connection, origin: View, proposal: VisibilityProposal, now: datetime
) -> Offer:
    value = await require_proposal(connection, origin, proposal, now)
    if value.state == proposal.target:
        return value
    cursor = await connection.execute(
        "UPDATE catalog_offers SET state=?,revision=revision+1,updated_at=MAX(updated_at,?) "
        "WHERE key=? AND revision=? AND state=?",
        (
            proposal.target.value,
            to_timestamp(now),
            proposal.offer_key,
            proposal.base_revision,
            proposal.previous.value,
        ),
    )
    if cursor.rowcount != 1:
        raise CatalogConflict()
    return await entries.load(connection, proposal.offer_key)
