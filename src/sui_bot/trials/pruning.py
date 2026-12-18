"""Delete only an expired grant observed by this bot through native compare-and-save."""

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from sui_bot.catalog.binding.transfers import protected
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import ClientForSave, NativePanelClient
from sui_bot.jobs.periodic import PeriodicWorker
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials import store
from sui_bot.trials.history_store import EndReason, ending
from sui_bot.trials.models import Grant
from sui_bot.trials.reading import TrialReads, owned
from sui_bot.trials.retention import past_retention

LOGGER = logging.getLogger(__name__)


class PruneTrials(PeriodicWorker):
    def __init__(
        self,
        database: Database,
        panel: NativePanelClient,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.database, self.panel, self.clock = database, panel, clock
        self.key = panel.settings.key
        self.trials = TrialReads(database, panel, self.key)
        self.after = 0
        super().__init__(self.scan, name="trial-retention", interval=60, logger=LOGGER)

    async def scan(self) -> None:
        grants = await self.trials.current_grants()
        async with (
            self.database.connect() as conn,
            conn.execute(
                "SELECT client_id FROM trial_pruning WHERE panel_key=?", (self.key,)
            ) as cur,
        ):
            in_flight = {row[0] for row in await cur.fetchall()}
        if not grants and not in_flight:
            return
        clients = {c.id: c for c in await self.panel.clients()}
        for key in in_flight - clients.keys():
            await self.release(key)
        async with self.database.connect() as conn:
            policy = await store.settings(conn)
        stamp = int(self.clock().timestamp())
        candidates = sorted(
            (key, grant)
            for grant in grants
            if (key := grant.client_id) is not None
            and key > self.after
            and (listed := clients.get(key)) is not None
            and (key in in_flight or past_retention(listed.expiry, policy.retention_days, stamp))
        )
        for key, grant in candidates[:8]:
            self.after = key
            try:
                await self.apply(grant, key)
            except PanelError:
                LOGGER.warning("Trial cleanup will reread native evidence")
        if len(candidates) <= 8:
            self.after = 0

    async def release(self, key: int) -> None:
        async with self.database.transaction() as conn:
            await conn.execute(
                "DELETE FROM trial_pruning WHERE panel_key=? AND client_id=?", (self.key, key)
            )

    async def apply(self, grant: Grant, key: int) -> None:
        guarded = await self.panel.client_for_save(key)
        if not await self.claim(grant, guarded):
            return
        await self.panel.save_current(guarded, "del", None)
        # A success envelope is emitted only after the native transaction commits.
        await self.release(key)

    async def claim(self, grant: Grant, guarded: ClientForSave) -> bool:
        card = guarded.client
        now = self.clock()
        async with self.database.transaction() as conn:
            async with conn.execute(
                "SELECT revision FROM trial_pruning WHERE panel_key=? AND client_id=?",
                (self.key, card.id),
            ) as cur:
                previous = await cur.fetchone()
            if previous is not None and previous[0] != guarded.revision:
                await conn.execute(
                    "DELETE FROM trial_pruning WHERE panel_key=? AND client_id=?",
                    (self.key, card.id),
                )
            config = await store.settings(conn)
            if (
                not owned(card, grant)
                or not past_retention(card.expiry, config.retention_days, int(now.timestamp()))
                or await store.latest(conn, grant.telegram_id, self.key) != grant
                or await protected(conn, card.id)
            ):
                return False
            async with conn.execute(
                "SELECT 1 FROM issued_trial_identity WHERE grant_id=? AND created_at=?",
                (grant.id, card.created_at),
            ) as cur:
                if await cur.fetchone() is None:
                    return False
            finished = await ending(conn, grant.id)
            if (
                finished is None
                or finished.reason != EndReason.EXPIRY
                or int(finished.finished_at.timestamp()) != card.expiry
            ):
                return False
            async with conn.execute(
                "SELECT 1 FROM access_maintenance WHERE panel_key=? AND client_id=? "
                "AND phase IN ('pending','claimed','review')",
                (self.key, card.id),
            ) as cur:
                if await cur.fetchone():
                    return False
            await conn.execute(
                "INSERT INTO trial_pruning VALUES(?,?,?,?,?) ON CONFLICT(grant_id) DO NOTHING",
                (grant.id, self.key, card.id, guarded.revision, to_timestamp(now)),
            )
            return True
