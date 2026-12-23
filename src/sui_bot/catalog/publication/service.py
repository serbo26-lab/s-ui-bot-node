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
        panel_key: str | None,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if (reader is None) != (panel_key is None):
            raise ValueError(
                "A native reader and local configuration key must be configured together"
            )
        self.database, self.reader, self.clock = database, reader, clock
        self.panel_key = REFERENCE.validate_python(panel_key) if panel_key is not None else None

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
        group = None
        if selected == SaleState.PUBLISHED:
            if binding is None or binding.panel_key != self.panel_key:
                raise GroupUnavailable()
            group = await verified_group(
                self.reader,
                self.panel_key,
                binding.group_name,
                self.database,
                "plan:" + binding.offer_key,
            )
            if not group.ready:
                raise GroupUnavailable()
        proposal = VisibilityProposal(
            offer_key=key,
            base_revision=revision,
            previous=value.state,
            target=selected,
            binding=binding,
            group=group,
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
            if binding is None or binding.panel_key != self.panel_key:
                raise GroupUnavailable()
            current = await verified_group(
                self.reader,
                self.panel_key,
                binding.group_name,
                self.database,
                "plan:" + binding.offer_key,
            )
            if current != proposal.group:
                raise GroupChanged()
            # A retained proposal may predate the readiness check at preview.
            if not current.ready:
                raise GroupUnavailable()
        async with self.database.transaction() as connection:
            return await store.apply(connection, origin, proposal, self.clock())
