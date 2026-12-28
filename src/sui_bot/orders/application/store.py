"""Persist one send claim; release only its matching commercial hold after proof."""

from datetime import datetime

import aiosqlite
from pydantic import TypeAdapter

from sui_bot import remarks, warp_access
from sui_bot.integrations.panel.native.changes import ExistingEdit
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.trial_conversion import TrialConversion
from sui_bot.orders.application.edits import Operation, recorded
from sui_bot.orders.application.models import Application, ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.models import Order
from sui_bot.payments.refunds import blocks_service
from sui_bot.storage.timestamps import from_timestamp, to_timestamp

# Both workers re-enter their existing readback path for a delayed panel result.
# Keep the review branch aligned with Application.can_readback. Only a new
# purchase with a private random name can recover without a command receipt.
PENDING_APPLICATION = """(
    a.order_id IS NULL OR a.phase='claimed' OR (
        a.phase='needs_review' AND COALESCE(
            (SELECT n.outcome IN ('acknowledged','unknown')
             FROM native_edit_receipts n WHERE n.application=a.order_id),
            o.kind='purchase' AND a.conversion_json IS NULL
        )
    )
)"""

TARGET = TypeAdapter(NewClient | ExistingEdit)


async def read(connection: aiosqlite.Connection, order_id: str) -> Application | None:
    async with connection.execute(
        "SELECT * FROM commercial_access_applications WHERE order_id=?", (order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    return Application(
        row["order_id"],
        row["panel_key"],
        TARGET.validate_json(row["target_json"]),
        from_timestamp(row["claimed_at"]),
        ApplicationPhase(row["phase"]),
        row["native_client_id"],
        from_timestamp(row["observed_at"]) if row["observed_at"] is not None else None,
        TrialConversion.model_validate_json(row["conversion_json"])
        if row["conversion_json"]
        else None,
        await recorded(connection, Operation.APPLICATION, order_id),
    )


async def pending_for_actor(
    connection: aiosqlite.Connection, actor_id: int, panel_key: str
) -> bool:
    async with connection.execute(
        "SELECT 1 FROM customers c JOIN commercial_orders o ON o.customer_ref=c.customer_ref "
        "JOIN commercial_access_applications a ON a.order_id=o.id "
        "JOIN unresolved_service u ON u.id=o.id "
        "WHERE c.telegram_id=? AND a.panel_key=? LIMIT 1",
        (actor_id, panel_key),
    ) as cursor:
        return await cursor.fetchone() is not None


async def claim(
    connection: aiosqlite.Connection,
    order: Order,
    actor_id: int,
    panel_key: str,
    target: NewClient | ExistingEdit,
    *,
    conversion: TrialConversion | None,
    at: datetime,
) -> Application:
    if await blocks_service(connection, order.id):
        raise ApplicationUnavailable()
    if await pending_for_actor(connection, actor_id, panel_key):
        raise ApplicationUnavailable()
    await connection.execute(
        "INSERT INTO commercial_access_applications "
        "(order_id,panel_key,target_json,conversion_json,claimed_at,phase) "
        "VALUES(?,?,?,?,?,'claimed')",
        (
            order.id,
            panel_key,
            target.model_dump_json(by_alias=True),
            conversion.model_dump_json() if conversion is not None else None,
            to_timestamp(at),
        ),
    )
    return await require(connection, order.id)


async def require(connection: aiosqlite.Connection, order_id: str) -> Application:
    saved = await read(connection, order_id)
    if saved is None:
        raise ApplicationUnavailable()
    return saved


async def result(
    connection: aiosqlite.Connection, order: Order, card: NativeClient | None, *, at: datetime
) -> Application:
    if card is None:
        await connection.execute(
            "UPDATE commercial_access_applications SET phase='needs_review' "
            "WHERE order_id=? AND phase='claimed'",
            (order.id,),
        )
    else:
        changed = await connection.execute(
            "UPDATE commercial_access_applications SET phase='applied',native_client_id=?,"
            "observed_at=MAX(claimed_at,?) WHERE order_id=? AND phase!='applied'",
            (card.id, to_timestamp(at), order.id),
        )
        saved = await require(connection, order.id)
        if changed.rowcount:
            await warp_access.remember(connection, saved.panel_key, card, saved.target.warp)
        await remarks.remember(connection, saved.panel_key, card, saved.target.remark)
        await connection.execute(
            "INSERT INTO service_after(order_id,card) VALUES(?,?) ON CONFLICT(order_id) DO NOTHING",
            (order.id, NativeClient.model_validate(card).model_dump_json(by_alias=True)),
        )
        await connection.execute(
            "DELETE FROM commercial_order_holds WHERE order_id=? AND customer_ref=?",
            (order.id, order.customer_ref),
        )
    return await require(connection, order.id)
