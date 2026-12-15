"""Retain the first observed completion independently of native client retention."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import aiosqlite

from sui_bot.storage.timestamps import from_timestamp, to_timestamp
from sui_bot.trials.models import Grant, Phase, TrialUnavailable


class EndReason(StrEnum):
    EXPIRY = "expiry"
    ABSENCE = "native_absence"
    PAID = "paid_observed"


@dataclass(frozen=True)
class Ending:
    finished_at: datetime
    observed_at: datetime
    reason: EndReason


async def ending(connection: aiosqlite.Connection, grant_id: str) -> Ending | None:
    async with connection.execute(
        "SELECT finished_at,observed_at,reason FROM trial_endings WHERE grant_id=?", (grant_id,)
    ) as cursor:
        row = await cursor.fetchone()
    return (
        Ending(from_timestamp(row[0]), from_timestamp(row[1]), EndReason(row[2]))
        if row is not None
        else None
    )


async def record(connection: aiosqlite.Connection, grant: Grant, value: Ending) -> None:
    finished, observed = to_timestamp(value.finished_at), to_timestamp(value.observed_at)
    if grant.phase != Phase.ISSUED or finished > observed or finished < grant.created_at:
        raise TrialUnavailable()
    await connection.execute(
        "INSERT INTO trial_endings(grant_id,finished_at,observed_at,reason) VALUES(?,?,?,?) "
        "ON CONFLICT(grant_id) DO NOTHING",
        (grant.id, finished, observed, EndReason(value.reason)),
    )
