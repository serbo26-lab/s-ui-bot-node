"""Preparation commits frozen paid work and grants no network or access permission."""

from datetime import datetime
from uuid import uuid4

import aiosqlite

from sui_bot.applications.codec import decode
from sui_bot.applications.intent import initial_renewal_request
from sui_bot.applications.models import ApplicationUnpaid, PreparedApplication
from sui_bot.integrations.panel.command_results import EntitlementContext
from sui_bot.orders import store as orders
from sui_bot.orders.codec import encode
from sui_bot.orders.models import Order
from sui_bot.payments.obligations.models import PaidObligation
from sui_bot.payments.reading import store as finance
from sui_bot.storage.database import Database
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp


async def existing(
    connection: aiosqlite.Connection, order: Order, obligation: PaidObligation
) -> PreparedApplication | None:
    async with connection.execute(
        "SELECT i.*,a.attempt_id,a.request_json,a.request_hash,a.expected_revision,"
        "a.profile_revision,a.created_at AS attempt_created_at FROM paid_application_intents i "
        "LEFT JOIN paid_application_attempts a ON a.order_id=i.order_id WHERE i.order_id=?",
        (order.id,),
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    if row["attempt_id"] is None:
        raise StoredDataError("Stored application intention has no durable attempt")
    return decode(row, order, obligation)


class PaidApplications:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def prepare_initial(
        self, order_id: str, customer_ref: str, context: EntitlementContext, *, now: datetime
    ) -> PreparedApplication:
        async with self.database.transaction() as connection:
            order = await orders.get(connection, order_id, customer_ref)
            facts = await finance.read(connection, order)
            if facts.receipt is None or facts.obligation is None:
                raise ApplicationUnpaid()
            prior = await existing(connection, order, facts.obligation)
            if prior is not None:
                return prior
            request = initial_renewal_request(
                order, facts.obligation, context, attempt_id=uuid4().hex
            )
            stamp = to_timestamp(now)
            snapshot_hash = encode(order.snapshot)[1]
            await connection.execute(
                "INSERT INTO paid_application_intents(order_id,customer_ref,snapshot_hash,"
                "command_json,command_hash,created_at) VALUES(?,?,?,?,?,?)",
                (
                    order.id,
                    order.customer_ref,
                    snapshot_hash,
                    request.command.canonical_bytes().decode(),
                    request.command.digest(),
                    stamp,
                ),
            )
            await connection.execute(
                "INSERT INTO paid_application_attempts(attempt_id,order_id,request_json,"
                "request_hash,expected_revision,profile_revision,created_at) VALUES(?,?,?,?,?,?,?)",
                (
                    request.execution.attempt_id,
                    order.id,
                    request.canonical_bytes().decode(),
                    request.digest(),
                    request.execution.expected_revision,
                    request.execution.profile_revision,
                    stamp,
                ),
            )
            result = await existing(connection, order, facts.obligation)
            if result is None:
                raise StoredDataError("Application preparation lost its committed data")
            return result
