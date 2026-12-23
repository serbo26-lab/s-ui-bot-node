"""Preserve local unsent proof and attribute an administrator decision explicitly."""

from collections.abc import Callable
from datetime import datetime

from sui_bot.orders import store
from sui_bot.orders.closure.models import OrderClosureUnsafe
from sui_bot.orders.closure.provider_schema import SCHEMA as PRIOR
from sui_bot.orders.closure.requested import dismiss
from sui_bot.orders.closure.store import abandon
from sui_bot.payments import store as payments
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp

SCHEMA = (
    """CREATE TABLE staff_abandonment(
        order_id TEXT PRIMARY KEY REFERENCES commercial_orders(id),
        actor_id INTEGER NOT NULL REFERENCES customers(telegram_id),
        approved_at INTEGER NOT NULL
    ) STRICT""",
    *(
        f"""CREATE TRIGGER staff_abandonment_no_{action} BEFORE {action} ON staff_abandonment
        BEGIN SELECT RAISE(ABORT,'Decision is immutable'); END"""
        for action in ("update", "delete")
    ),
    "DROP TRIGGER order_closure_requires_unsent",
    PRIOR[8].replace(
        "c.telegram_id=NEW.actor_id",
        """(c.telegram_id=NEW.actor_id OR EXISTS (
        SELECT 1 FROM staff_abandonment x WHERE x.order_id=NEW.order_id
        AND x.actor_id=NEW.actor_id AND x.approved_at=NEW.closed_at))""",
    ),
)


async def close(
    db: Database,
    administrator: Callable[[int], bool],
    actor: int,
    key: str,
    customer: str,
    now: datetime,
) -> None:
    async with db.transaction() as conn:
        if not administrator(actor):
            raise OrderClosureUnsafe()
        order = await store.get(conn, key, customer)
        async with conn.execute(
            "SELECT 1 FROM commercial_order_closures WHERE order_id=? UNION ALL "
            "SELECT 1 FROM invoice_dismissals WHERE order_id=?",
            (key, key),
        ) as cur:
            if await cur.fetchone():
                raise OrderClosureUnsafe()
        await conn.execute(
            "INSERT INTO staff_abandonment VALUES(?,?,?)", (key, actor, to_timestamp(now))
        )
        if await payments.reference(conn, key, customer) is not None:
            await dismiss(conn, order, now)
        else:
            await abandon(conn, order, actor, now)
