"""Explicit, reviewed updates of display labels through native conditional writes."""

from dataclasses import dataclass

from sui_bot import remarks
from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.catalog.binding.transfers import protected
from sui_bot.client_batch import Clients
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import NativeClient


@dataclass(frozen=True)
class Batch:
    cards: list[NativeClient]
    skipped: int
    signature: str


class Updates(Clients):
    async def eligible(self, card: NativeClient, label: remarks.Label) -> bool:
        async with self.db.connect() as conn:
            return (
                card.guarded_write
                and card.created_at > 0
                and card.remark != label.render(card.name)
                and await remarks.automatic(conn, self.key, card)
                and not await protected(conn, card.id)
                and await remarks.read(conn, label.scope) == label
            )

    async def review(self, label: remarks.Label) -> Batch:
        candidates = await self.candidates(label.scope)
        cards = []
        facts = [self.key, label.scope, label.pattern, label.title, str(label.revision)]
        for listed in sorted(candidates, key=lambda c: c.id):
            card = await self.panel.client(listed.id)
            if (card.name, card.created_at, card.desc, card.group) != (
                listed.name,
                listed.created_at,
                listed.desc,
                listed.group,
            ):
                raise PanelError("client_identity_conflict")
            if await self.eligible(card, label):
                facts.append(
                    repr((card.id, card.created_at, card.name, card.group, card.desc, card.remark))
                )
                cards.append(card)
        return Batch(cards, len(candidates) - len(cards), remarks.digest(repr(facts)))

    async def apply(self, label: remarks.Label, batch: Batch, signature: str) -> int:
        if batch.signature != signature:
            raise PanelError("client_identity_conflict")
        done = 0
        for card in batch.cards:
            if not await self.eligible(card, label):
                continue
            value = label.render(card.name)
            edit = preserve(card, card.group).model_copy(
                update={"remark": value, "previous_remark": card.remark}
            )
            try:
                await self.panel.edit_access(edit)
                result = await self.panel.client(card.id)
            except PanelError:
                continue
            if result.remark == value and result.name == card.name and edit.applied(result):
                async with self.db.transaction() as conn:
                    await remarks.remember(conn, self.key, result, value)
                done += 1
        return done
