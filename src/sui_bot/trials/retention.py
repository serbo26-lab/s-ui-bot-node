"""Non-destructive inventory. A reviewed candidate never authorizes native delete."""

from dataclasses import dataclass
from datetime import datetime

from sui_bot.catalog.binding.transfers import protected
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.reading import observe_clients
from sui_bot.trials import store
from sui_bot.trials.models import TrialUnavailable
from sui_bot.trials.reading import TrialReads, owned


@dataclass(frozen=True)
class Report:
    retained: int
    eligible: int
    guarded: int
    tasks: int


def past_retention(expiry: int, retention_days: int, stamp: int) -> bool:
    return expiry > 0 and expiry + retention_days * 86400 <= stamp


async def inventory(source: TrialReads, now: datetime) -> Report:
    stamp = to_timestamp(now) // 1_000_000
    grants = await source.current_grants()
    clients = {c.id: c for c in await observe_clients(source.panel)} if grants else {}
    retained = eligible = guarded = 0
    async with source.database.connect() as conn:
        await conn.execute("BEGIN")
        policy = await store.settings(conn)
        async with conn.execute(
            "SELECT count(*) FROM access_maintenance WHERE panel_key=? AND grant_id IS NOT NULL "
            "AND phase IN ('pending','claimed','review')",
            (source.panel_key,),
        ) as cur:
            row = await cur.fetchone()
            if row is None:
                raise TrialUnavailable()
            tasks = row[0]
        for grant in grants:
            client = clients.get(grant.client_id or 0)
            if not client or not owned(client, grant):
                continue
            retained += 1
            if not past_retention(client.expiry, policy.retention_days, stamp):
                continue
            if await store.latest(conn, grant.telegram_id, source.panel_key) != grant:
                raise TrialUnavailable()
            async with conn.execute(
                "SELECT 1 FROM trial_endings e WHERE e.grant_id=? AND e.reason='expiry' "
                "AND e.finished_at=? AND NOT EXISTS (SELECT 1 FROM access_maintenance "
                "WHERE grant_id=e.grant_id AND phase IN ('pending','claimed','review'))",
                (grant.id, client.expiry * 1_000_000),
            ) as cur:
                safe = await cur.fetchone()
            if safe and not await protected(conn, client.id):
                eligible += 1
            else:
                guarded += 1
    return Report(retained, eligible, guarded, tasks)
