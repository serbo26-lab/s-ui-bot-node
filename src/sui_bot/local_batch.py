"""Review local assignments separately from saving a future issuance policy."""

from dataclasses import dataclass
from hashlib import sha256

from sui_bot import local_access
from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.binding.transfers import protected
from sui_bot.catalog.group_facts import verified_group
from sui_bot.client_batch import Clients
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.trials import basis


@dataclass(frozen=True)
class Review:
    signature: str
    cards: list[NativeClient]
    ids: list[int]
    skipped: int


class LocalBatch(Clients):
    async def group(self, scope: str) -> str:
        async with self.db.connect() as conn:
            if scope == "trial":
                return (await basis.select(conn, self.key, inherited=True)).binding.group_name
            rows = await conn.execute_fetchall(
                "SELECT group_name FROM catalog_native_group_bindings "
                "WHERE offer_key=? AND panel_key=?",
                (scope.removeprefix("plan:"), self.key),
            )
            name = next((str(row[0]) for row in rows), None)
            if not name:
                raise GroupUnavailable()
            return name

    async def idle(self, identifier: int) -> bool:
        async with self.db.connect() as conn:
            return not await protected(conn, identifier)

    async def review(self, scope: str) -> Review:
        name = await self.group(scope)
        group = await verified_group(self.panel, self.key, name, self.db, scope)
        ids = group.local_ids
        if not group.ready or ids is None or not self.panel.settings.conditional_client_writes:
            raise GroupUnavailable()
        candidates = await self.candidates(scope)
        cards = []
        facts = [scope, self.key, group.fingerprint()]
        for listed in sorted(candidates, key=lambda c: c.id):
            card = await self.panel.client(listed.id)
            if (card.name, card.desc, card.group, card.created_at) != (
                listed.name,
                listed.desc,
                name,
                listed.created_at,
            ):
                raise GroupUnavailable()
            if card.guarded_write and sorted(card.inbounds) != ids and await self.idle(card.id):
                cards.append(card)
                facts.append(repr((card.id, card.inbounds, fingerprint(card))))
        return Review(
            sha256(repr(facts).encode()).hexdigest(), cards, ids, len(candidates) - len(cards)
        )

    async def apply(self, scope: str, review: Review, signature: str, revision: int) -> int:
        if review.signature != signature:
            raise GroupUnavailable()
        done = 0
        for card in review.cards:
            async with self.db.connect() as conn:
                current = await local_access.read(conn, self.key, scope)
            if current.revision != revision:
                break
            if not await self.idle(card.id):
                continue
            edit = preserve(card, card.group).model_copy(
                update={"local_ids": review.ids, "previous_ids": card.inbounds}
            )
            try:
                await self.panel.edit_access(edit)
                if edit.applied(await self.panel.client(card.id)):
                    done += 1
            except PanelError:
                continue
        return done
