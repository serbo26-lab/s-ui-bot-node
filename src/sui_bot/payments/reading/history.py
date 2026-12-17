"""One order history projection, explicitly scoped to a customer or authorized staff."""

from collections.abc import Callable
from dataclasses import dataclass

from sui_bot.identifiers import positive
from sui_bot.orders import store as orders
from sui_bot.orders.models import OrderUnavailable
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.payments.reading.store import read
from sui_bot.storage.database import Database


@dataclass(frozen=True, repr=False)
class Record:
    owner: int
    value: FinancialOrder


@dataclass(frozen=True)
class Page:
    records: tuple[Record, ...]
    count: int


class History:
    def __init__(self, database: Database, administrator: Callable[[int], bool]) -> None:
        self.db, self.administrator = database, administrator

    async def page(
        self, actor: int, *, staff: bool, page: int = 0, order_id: str | None = None
    ) -> Page:
        positive(actor)
        if (
            type(page) is not int
            or not 0 <= page <= 1_000_000
            or (staff and not self.administrator(actor))
        ):
            raise OrderUnavailable()
        query = (
            " FROM commercial_orders o JOIN customers c ON o.customer_ref=c.customer_ref "
            "WHERE (? OR c.telegram_id=?) AND (? IS NULL OR o.id=?)"
        )
        params = (int(staff), actor, order_id, order_id)
        async with self.db.connect() as conn:
            await conn.execute("BEGIN")
            async with conn.execute("SELECT COUNT(*)" + query, params) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise OrderUnavailable()
            async with conn.execute(
                "SELECT o.id,o.customer_ref,c.telegram_id"
                + query
                + " ORDER BY o.created_at DESC,o.id DESC LIMIT 6 OFFSET ?",
                (*params, page * 6),
            ) as cursor:
                rows = await cursor.fetchall()
            items = []
            for key, customer, owner in rows:
                order = await orders.get(conn, key, customer)
                items.append(Record(owner, await read(conn, order)))
        return Page(tuple(items), (int(row[0]) + 5) // 6)

    async def selected(self, actor: int, order_id: str, *, staff: bool) -> Record:
        records = (await self.page(actor, staff=staff, order_id=order_id)).records
        if len(records) != 1:
            raise OrderUnavailable()
        return records[0]
