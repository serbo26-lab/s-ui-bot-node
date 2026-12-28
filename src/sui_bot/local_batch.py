"""Review scoped assignments separately from saving a future issuance policy."""

from dataclasses import dataclass
from hashlib import sha256

from sui_bot import local_access, warp_access
from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.binding.transfers import protected
from sui_bot.catalog.group_facts import verified_group
from sui_bot.client_batch import Clients
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.changes import ExistingEdit, fingerprint
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.warp import Assignment
from sui_bot.storage.database import Database
from sui_bot.trials import basis


@dataclass(frozen=True)
class Review:
    signature: str
    cards: list[NativeClient]
    ids: list[int]
    skipped: int
    changes: dict[int, Assignment]


class LocalBatch(Clients):
    def __init__(self, db: Database, panel: NativePanelClient, *, warp: bool = False) -> None:
        super().__init__(db, panel)
        self.warp = warp
        self.store = warp_access if warp else local_access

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

    async def policy(self, scope: str, name: str) -> tuple[list[int], str]:
        if not self.panel.settings.conditional_client_writes:
            raise GroupUnavailable()
        if self.warp:
            await verified_group(self.panel, self.key, name)
            selected = await warp_access.validate(self.db, self.panel, self.key, scope)
            if not selected.revision:
                raise GroupUnavailable()
            return sorted(selected.items), repr((name, selected))
        group = await verified_group(self.panel, self.key, name, self.db, scope)
        if not group.ready or group.local_ids is None:
            raise GroupUnavailable()
        return group.local_ids, group.fingerprint()

    async def needs_change(
        self, card: NativeClient, ids: list[int], changes: dict[int, Assignment]
    ) -> bool:
        if not card.guarded_write or not await self.idle(card.id):
            return False
        if not self.warp:
            return sorted(card.inbounds) != ids
        async with self.db.connect() as conn:
            change = await warp_access.plan(conn, self.key, ids, card)
        if change is None or change.before == change.after:
            return False
        changes[card.id] = change
        return True

    async def review(self, scope: str) -> Review:
        name = await self.group(scope)
        ids, policy = await self.policy(scope, name)
        candidates = await self.candidates(scope)
        cards = []
        changes: dict[int, Assignment] = {}
        facts = [scope, self.key, policy]
        for listed in sorted(candidates, key=lambda c: c.id):
            card = await self.panel.client(listed.id)
            if (card.name, card.desc, card.group, card.created_at) != (
                listed.name,
                listed.desc,
                name,
                listed.created_at,
            ):
                raise GroupUnavailable()
            if await self.needs_change(card, ids, changes):
                cards.append(card)
                facts.append(
                    repr((card.id, card.inbounds, fingerprint(card), changes.get(card.id)))
                )
        return Review(
            sha256(repr(facts).encode()).hexdigest(),
            cards,
            ids,
            len(candidates) - len(cards),
            changes,
        )

    async def write(self, edit: ExistingEdit) -> bool:
        try:
            await self.panel.edit_access(edit)
            confirmed = await self.panel.client(edit.client_id)
        except PanelError:
            return False
        if not edit.applied(confirmed):
            return False
        if edit.warp is not None:
            async with self.db.transaction() as conn:
                await warp_access.remember(conn, self.key, confirmed, edit.warp)
        return True

    async def apply(self, scope: str, review: Review, signature: str, revision: int) -> int:
        if review.signature != signature:
            raise GroupUnavailable()
        done = 0
        for card in review.cards:
            async with self.db.connect() as conn:
                current = await self.store.read(conn, self.key, scope)
            if current.revision != revision:
                break
            if not await self.idle(card.id):
                continue
            fields: dict[str, object] = (
                {"warp": review.changes[card.id]}
                if self.warp
                else {"local_ids": review.ids, "previous_ids": card.inbounds}
            )
            edit = preserve(card, card.group).model_copy(update=fields)
            if await self.write(edit):
                done += 1
        return done
