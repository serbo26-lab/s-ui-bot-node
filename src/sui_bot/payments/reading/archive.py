"""Legacy monetary evidence is visible without granting payment or delivery rights."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import aiosqlite

from sui_bot.migration.exchange import HistoricalOrder
from sui_bot.orders.models import OrderUnavailable


async def historical(
    conn: aiosqlite.Connection, *, until: int, admins: str = "[]", owner: int | None = None
) -> AsyncIterator[HistoricalOrder]:
    async with conn.execute(
        "SELECT record FROM historical_orders WHERE created_at<=? "
        "AND (? IS NULL OR owner=?) AND owner NOT IN (SELECT value FROM json_each(?))",
        (until, owner, owner, admins),
    ) as cur:
        async for row in cur:
            yield HistoricalOrder.model_validate_json(row[0])


@dataclass(frozen=True)
class ArchivedRecord:
    order: HistoricalOrder = field(repr=False)
    title: str
    unresolved: bool

    @property
    def status(self) -> str:
        if self.order.refunded_minor and self.order.refunded_minor == (
            self.order.received_minor or self.order.verified_minor
        ):
            return "refunded"
        if self.unresolved:
            return "review"
        if self.order.applied_at:
            return "applied"
        if self.order.verified_at:
            return "paid"
        return "closed"


async def archived(
    conn: aiosqlite.Connection, actor: int, key: str, *, staff: bool
) -> ArchivedRecord:
    async with conn.execute(
        "SELECT h.record,h.unresolved,o.title FROM historical_orders h "
        "LEFT JOIN catalog_offers o ON o.key=json_extract(h.record,'$.offer') "
        "WHERE h.id=? AND (h.owner=? OR ?)",
        (key, actor, int(staff)),
    ) as cur:
        row = await cur.fetchone()
    if row is None:
        raise OrderUnavailable()
    order = HistoricalOrder.model_validate_json(row[0])
    return ArchivedRecord(order, row[2] or order.offer, bool(row[1]))
