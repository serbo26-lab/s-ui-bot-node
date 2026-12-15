"""Record technical proof and financially eligible settlement in one SQL writer."""

from datetime import datetime

import aiosqlite

from sui_bot.applications import decisions, funding, source
from sui_bot.applications.models import PreparedApplication
from sui_bot.applications.outcome_models import ApplicationFundingReview, ApplicationOutcome
from sui_bot.integrations.panel.command_results import CommandResult
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import from_timestamp, to_timestamp


async def settled_at(connection: aiosqlite.Connection, order_id: str) -> datetime | None:
    async with connection.execute(
        "SELECT settled_at FROM paid_application_settlements WHERE order_id=?", (order_id,)
    ) as cursor:
        row = await cursor.fetchone()
    return from_timestamp(row["settled_at"]) if row is not None else None


async def commit(
    connection: aiosqlite.Connection, prepared: PreparedApplication, row: aiosqlite.Row
) -> None:
    async with connection.execute(
        "SELECT d.* FROM paid_application_commits c "
        "JOIN paid_application_decisions d ON d.id=c.decision_id WHERE c.order_id=?",
        (prepared.order_id,),
    ) as cursor:
        prior = await cursor.fetchone()
    if prior is not None:
        decisions.consistent(decisions.decode(prior, prepared), decisions.decode(row, prepared))
        return
    await connection.execute(
        "INSERT INTO paid_application_commits(order_id,decision_id) VALUES(?,?)",
        (prepared.order_id, row["id"]),
    )


async def record(
    connection: aiosqlite.Connection,
    order_id: str,
    customer_ref: str,
    result: CommandResult,
    now: datetime,
) -> ApplicationOutcome:
    paid = await source.load(connection, order_id, customer_ref)
    prepared = paid.prepared
    row = await decisions.append(connection, prepared, result, now)
    checked = decisions.decode(row, prepared)
    blocked = False
    try:
        await funding.require_current(connection, paid.reference)
    except ApplicationFundingReview:
        blocked = True
    settlement = await settled_at(connection, order_id)
    if checked.attempt.state == "committed":
        await commit(connection, prepared, row)
        if not blocked and settlement is None:
            await connection.execute(
                "INSERT INTO paid_application_settlements(order_id,settled_at) VALUES(?,?)",
                (order_id, to_timestamp(now)),
            )
            settlement = from_timestamp(to_timestamp(now))
    return ApplicationOutcome(
        order_id, checked, from_timestamp(row["observed_at"]), settlement, blocked
    )


class PaidApplicationResults:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def record(
        self,
        order_id: str,
        customer_ref: str,
        result: CommandResult,
        *,
        now: datetime,
    ) -> ApplicationOutcome:
        async with self.database.transaction() as connection:
            return await record(connection, order_id, customer_ref, result, now)
