"""One order history projection, explicitly scoped to a customer or authorized staff."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from sui_bot.identifiers import SQLITE_INTEGER_MAX, positive
from sui_bot.orders import store as orders
from sui_bot.orders.models import OrderUnavailable
from sui_bot.payments.problems import CONFLICT, CORRECTION
from sui_bot.payments.reading.archive import ArchivedRecord, archived
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.payments.reading.store import read
from sui_bot.payments.refunds import SETTLEMENT_REVIEW
from sui_bot.storage.database import Database


class Mode(StrEnum):
    ALL = "all"
    AWAITING = "awaiting"
    APPLIED = "applied"
    CLOSED = "closed"
    PROBLEMS = "problems"
    REFUNDS = "refunds"


FILTERS = {
    Mode.ALL: "1",
    Mode.AWAITING: "o.amount_minor>0 AND s.order_id IS NULL AND x.order_id IS NULL "
    "AND d.order_id IS NULL "
    "AND NOT EXISTS (SELECT 1 FROM payment_adjustments p WHERE p.order_id=o.id) "
    f"AND NOT ({SETTLEMENT_REVIEW}) AND NOT ({CONFLICT})",
    Mode.APPLIED: "a.phase='applied'",
    Mode.CLOSED: "((s.order_id IS NULL AND (x.order_id IS NOT NULL OR d.order_id IS NOT NULL)) "
    "OR e.order_id IS NOT NULL)",
    Mode.PROBLEMS: "((s.order_id IS NOT NULL AND coalesce(a.phase,'')!='applied' "
    f"AND e.order_id IS NULL) OR ({SETTLEMENT_REVIEW}) OR {CONFLICT} OR {CORRECTION})",
    Mode.REFUNDS: "EXISTS (SELECT 1 FROM payment_adjustments p WHERE p.order_id=o.id)",
}
ARCHIVE_FILTERS = {
    Mode.ALL: "1",
    Mode.AWAITING: "0",
    Mode.APPLIED: "json_extract(h.record,'$.applied_at') IS NOT NULL",
    Mode.CLOSED: "NOT h.unresolved AND json_extract(h.record,'$.applied_at') IS NULL "
    "AND json_extract(h.record,'$.verified_at') IS NULL",
    Mode.PROBLEMS: "h.unresolved=1",
    Mode.REFUNDS: "json_extract(h.record,'$.refunded_minor') IS NOT NULL",
}


def search_query(raw: str) -> str:
    value = raw.strip()
    if re.fullmatch(r"[#№][a-fA-F\d]{8}|[#№][a-fA-F\d]{32}|[#№][1-9]\d{0,18}", value, re.ASCII):
        return "#" + value[1:].lower()
    if re.fullmatch(r"[1-9]\d{0,18}", value, re.ASCII) and int(value) <= SQLITE_INTEGER_MAX:
        return value
    raise ValueError("Invalid payment search")


@dataclass(frozen=True, repr=False)
class Record:
    owner: int
    value: FinancialOrder
    username: str | None = None
    source_title: str | None = None


@dataclass(frozen=True)
class Page:
    records: tuple[Record | ArchivedRecord, ...]
    count: int


class History:
    def __init__(self, database: Database, administrator: Callable[[int], bool]) -> None:
        self.db, self.administrator = database, administrator

    async def page(
        self,
        actor: int,
        *,
        staff: bool,
        page: int = 0,
        order_id: str | None = None,
        mode: Mode = Mode.ALL,
        owner: int | None = None,
        number: str | None = None,
    ) -> Page:
        positive(actor)
        if (
            type(page) is not int
            or not 0 <= page <= 1_000_000
            or (staff and not self.administrator(actor))
        ):
            raise OrderUnavailable()
        if (not staff and (owner is not None or mode != Mode.ALL)) or not isinstance(mode, Mode):
            raise OrderUnavailable()
        size = 15
        query = (
            " FROM commercial_orders o JOIN customers c ON o.customer_ref=c.customer_ref "
            "LEFT JOIN service_authorizations s ON s.order_id=o.id "
            "LEFT JOIN commercial_order_closures x ON x.order_id=o.id "
            "LEFT JOIN invoice_dismissals d ON d.order_id=o.id "
            "LEFT JOIN commercial_access_applications a ON a.order_id=o.id "
            "LEFT JOIN expired_access_changes e ON e.order_id=o.id AND o.amount_minor=0 "
            "WHERE (? OR c.telegram_id=?) AND (? IS NULL OR o.id=?) "
            "AND (? IS NULL OR c.telegram_id=?) "
            "AND (? IS NULL OR substr(o.id,1,length(?))=?) AND " + FILTERS[mode]
        )
        history = (
            " FROM historical_orders h WHERE (? OR h.owner=?) "
            "AND (? IS NULL OR h.owner=?) AND (? IS NULL OR h.id=?) "
            "AND ? IS NULL AND " + ARCHIVE_FILTERS[mode]
        )
        current_params = (
            int(staff),
            actor,
            order_id,
            order_id,
            owner,
            owner,
            number,
            number,
            number,
        )
        archive_params = (int(staff), actor, owner, owner, number, number, order_id)
        params = (*current_params, *archive_params)
        async with self.db.connect() as conn:
            await conn.execute("BEGIN")
            async with conn.execute(
                "SELECT (SELECT COUNT(*)" + query + ")+(SELECT COUNT(*)" + history + ")", params
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                raise OrderUnavailable()
            async with conn.execute(
                "SELECT o.id,o.customer_ref,c.telegram_id,c.username,"
                "(SELECT json_extract(r.proposal,'$.source_title') FROM access_reviews r "
                "WHERE r.request_key=o.request_key),o.created_at AS created,0 AS archive"
                + query
                + " UNION ALL SELECT h.id,NULL,h.owner,NULL,NULL,h.created_at,1"
                + history
                + " ORDER BY created DESC,archive,id DESC LIMIT ? OFFSET ?",
                (*params, size, page * size),
            ) as cursor:
                rows = await cursor.fetchall()
            items: list[Record | ArchivedRecord] = []
            for key, customer, person, username, title, _, is_archive in rows:
                if is_archive:
                    items.append(await archived(conn, actor, key, staff=staff))
                else:
                    order = await orders.get(conn, key, customer)
                    items.append(Record(person, await read(conn, order), username, title))
        return Page(tuple(items), (int(row[0]) + size - 1) // size)

    async def selected(self, actor: int, order_id: str, *, staff: bool) -> Record:
        records = (await self.page(actor, staff=staff, order_id=order_id)).records
        if len(records) != 1 or not isinstance(records[0], Record):
            raise OrderUnavailable()
        return records[0]

    async def archived(self, actor: int, key: str, *, staff: bool) -> ArchivedRecord:
        if staff and not self.administrator(actor):
            raise OrderUnavailable()
        async with self.db.connect() as conn:
            return await archived(conn, actor, key, staff=staff)
