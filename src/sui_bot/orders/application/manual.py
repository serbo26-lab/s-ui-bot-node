"""Privileged execution of an existing reviewed order never creates financial evidence."""

from collections.abc import Callable
from datetime import datetime

import aiosqlite

from sui_bot.orders import admission
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.application.source import purchase
from sui_bot.orders.models import Order
from sui_bot.payments.issuance.models import CreationPhase
from sui_bot.payments.reading.models import FinancialOrder
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp


async def authorized(connection: aiosqlite.Connection, order_id: str) -> bool:
    async with connection.execute(
        "SELECT 1 FROM manual_fulfillments WHERE order_id=?", (order_id,)
    ) as cursor:
        return await cursor.fetchone() is not None


def eligible(value: FinancialOrder) -> bool:
    from sui_bot.orders.models import NativeOrderSnapshot, OrderKind

    terms = value.order.snapshot
    return (
        isinstance(terms, NativeOrderSnapshot)
        and (terms.kind == OrderKind.PURCHASE or value.reviewed_change)
        and terms.charge.amount_minor > 0
        and not value.dismissed
        and value.receipt is None
        and value.adjustment is None
        and not value.settlement_review
        and value.application is None
        and value.manual_at is None
        and (
            value.creation is None
            or value.creation.phase not in (CreationPhase.REQUESTED, CreationPhase.UNKNOWN)
        )
    )


class ManualFulfillment:
    def __init__(
        self, database: Database, administrator: Callable[[int], bool], panel_key: str
    ) -> None:
        self.database, self.administrator, self.panel_key = database, administrator, panel_key

    async def authorize(self, actor: int, order: Order, *, now: datetime) -> None:
        from sui_bot.orders.store import get
        from sui_bot.payments.reading.store import read

        async with self.database.transaction() as connection:
            if not self.administrator(actor):
                raise ApplicationUnavailable()
            saved = await get(connection, order.id, order.customer_ref)
            if saved != order:
                raise ApplicationUnavailable()
            if await authorized(connection, order.id):
                return
            projection = await read(connection, saved)
            if not eligible(projection) or now < saved.created_at:
                raise ApplicationUnavailable()
            if projection.reviewed_change:
                from sui_bot.orders.models import NativeOrderSnapshot

                if (
                    not isinstance(saved.snapshot, NativeOrderSnapshot)
                    or saved.snapshot.target.panel_key != self.panel_key
                ):
                    raise ApplicationUnavailable()
            else:
                await purchase(connection, saved, self.panel_key)
            await admission.require_clear(connection, saved.customer_ref, excluding=saved.id)
            await connection.execute(
                "INSERT INTO manual_fulfillments VALUES(?,?,?)",
                (saved.id, actor, to_timestamp(now)),
            )
