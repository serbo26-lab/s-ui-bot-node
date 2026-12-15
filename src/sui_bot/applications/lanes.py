"""Subscription ownership outlives transport leases until native outcome is known."""

import aiosqlite

from sui_bot.applications import decisions
from sui_bot.applications.models import PreparedApplication


async def owns(connection: aiosqlite.Connection, prepared: PreparedApplication) -> bool:
    command = prepared.request.command
    async with connection.execute(
        "SELECT 1 FROM paid_application_lanes "
        "WHERE panel_id=? AND subscription_id=? AND order_id=?",
        (command.panel_id, command.subscription_id, prepared.order_id),
    ) as cursor:
        return await cursor.fetchone() is not None


async def acquire(connection: aiosqlite.Connection, prepared: PreparedApplication) -> bool:
    command = prepared.request.command
    async with connection.execute(
        "SELECT order_id FROM paid_application_lanes WHERE panel_id=? AND subscription_id=?",
        (command.panel_id, command.subscription_id),
    ) as cursor:
        row = await cursor.fetchone()
    if row is not None:
        return bool(row["order_id"] == prepared.order_id)
    await connection.execute(
        "INSERT INTO paid_application_lanes(panel_id,subscription_id,order_id) VALUES(?,?,?)",
        (command.panel_id, command.subscription_id, prepared.order_id),
    )
    return True


async def release(connection: aiosqlite.Connection, order_id: str) -> None:
    # Native SQL refuses deletion when the latest known outcome is unresolved.
    await connection.execute("DELETE FROM paid_application_lanes WHERE order_id=?", (order_id,))


async def committed(connection: aiosqlite.Connection, prepared: PreparedApplication) -> bool:
    async with connection.execute(
        "SELECT d.* FROM paid_application_commits c "
        "JOIN paid_application_decisions d ON d.id=c.decision_id WHERE c.order_id=?",
        (prepared.order_id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return False
    return decisions.decode(row, prepared).attempt.state == "committed"
