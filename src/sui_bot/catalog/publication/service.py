"""Read the panel outside write transactions, then commit a reviewed visibility target."""

from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.catalog.binding.models import GroupChanged, GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import REFERENCE, verified_group
from sui_bot.catalog.models import Offer, SaleState
from sui_bot.catalog.publication import store
from sui_bot.catalog.publication.models import PublicationUnavailable, VisibilityProposal
from sui_bot.navigation.models import View
from sui_bot.storage.database import Database


def utc_now() -> datetime:
    return datetime.now(UTC)


class CatalogVisibility:
    def __init__(
        self,
        database: Database,
        reader: GroupReader | None,
        panel_id: str | None,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if (reader is None) != (panel_id is None):
            raise ValueError("A panel reader and identity must be configured together")
        self.database, self.reader, self.clock = database, reader, clock
        self.panel_id = REFERENCE.validate_python(panel_id) if panel_id is not None else None

    async def preview(
        self, origin: View, key: str, revision: int, target: SaleState
    ) -> VisibilityProposal:
        selected = SaleState(target)
        if selected == SaleState.DRAFT:
            raise PublicationUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            value, binding = await store.source(
                connection, origin, key, revision, selected, self.clock()
            )
        profile = None
        if selected == SaleState.PUBLISHED:
            if binding is None or binding.panel_id != self.panel_id:
                raise GroupUnavailable()
            profile = await verified_group(self.reader, self.panel_id, binding.profile_id)
        proposal = VisibilityProposal(
            offer_key=key,
            base_revision=revision,
            previous=value.state,
            target=selected,
            binding=binding,
            profile=profile,
        )
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            await store.require_proposal(connection, origin, proposal, self.clock())
        return proposal

    async def confirm(self, origin: View, proposal: VisibilityProposal) -> Offer:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            await store.require_proposal(connection, origin, proposal, self.clock())
        if proposal.target == SaleState.PUBLISHED:
            binding = proposal.binding
            if binding is None or binding.panel_id != self.panel_id:
                raise GroupUnavailable()
            current = await verified_group(self.reader, self.panel_id, binding.profile_id)
            if current != proposal.profile:
                raise GroupChanged()
        async with self.database.transaction() as connection:
            return await store.apply(connection, origin, proposal, self.clock())
