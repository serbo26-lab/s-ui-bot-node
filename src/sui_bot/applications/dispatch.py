"""Commit each exact transport claim before I/O, then recover by receipt lookup."""

from datetime import datetime, timedelta
from typing import Literal, cast
from uuid import uuid4

from sui_bot.applications import dispatch_store as work
from sui_bot.applications import funding, lanes, outcomes, source
from sui_bot.applications.dispatch_models import (
    ApplicationClaim,
    ApplicationLeaseLost,
    DispatchCode,
)
from sui_bot.applications.outcome_models import ApplicationFundingReview, ApplicationOutcome
from sui_bot.integrations.panel.command_results import CommandResult
from sui_bot.storage.database import Database
from sui_bot.storage.errors import StoredDataError
from sui_bot.storage.timestamps import to_timestamp

LEASE_DURATION = timedelta(seconds=120)


class ApplicationDispatch:
    def __init__(self, database: Database) -> None:
        self.database = database

    async def claim(
        self, order_id: str, customer_ref: str, *, now: datetime
    ) -> ApplicationClaim | None:
        stamp = to_timestamp(now)
        async with self.database.transaction() as connection:
            paid = await source.load(connection, order_id, customer_ref)
            current = await work.get(connection, order_id)
            if await lanes.committed(connection, paid.prepared):
                await work.finish(connection, order_id, "done", DispatchCode.COMMITTED, now)
                await lanes.release(connection, order_id)
                return None
            if current["action"] not in {"send", "lookup"} or current["next_attempt_at"] > stamp:
                return None
            if current["lease_token"] is not None and current["lease_until"] > stamp:
                return None
            if current["generation"] > 0 and not await lanes.owns(connection, paid.prepared):
                raise StoredDataError("Unknown paid operation has no subscription lane")
            if current["action"] == "send":
                try:
                    await funding.require_current(connection, paid.reference)
                except ApplicationFundingReview:
                    await work.finish(connection, order_id, "review", DispatchCode.FUNDING, now)
                    return None
            if not await lanes.acquire(connection, paid.prepared):
                return None
            selected = ApplicationClaim(
                paid.prepared,
                customer_ref,
                uuid4().hex,
                current["generation"] + 1,
                cast(Literal["send", "lookup"], current["action"]),
                now + LEASE_DURATION,
            )
            await connection.execute(
                "INSERT INTO paid_application_claims(token,order_id,attempt_id,generation,"
                "action,created_at,lease_until) VALUES(?,?,?,?,?,?,?)",
                (
                    selected.token,
                    order_id,
                    paid.prepared.request.execution.attempt_id,
                    selected.generation,
                    selected.action,
                    stamp,
                    to_timestamp(selected.lease_until),
                ),
            )
            # A crash from this point can only recover through GET. Neither an
            # expired lease nor a transport failure changes this back to send.
            await connection.execute(
                "UPDATE paid_application_work SET action='lookup',lease_token=?,lease_until=?,"
                "generation=? WHERE order_id=?",
                (selected.token, to_timestamp(selected.lease_until), selected.generation, order_id),
            )
            return selected

    async def authorize_send(self, selected: ApplicationClaim, *, now: datetime) -> bool:
        async with self.database.transaction() as connection:
            paid = await source.load(connection, selected.prepared.order_id, selected.customer_ref)
            if (
                not await work.owns(connection, selected)
                or paid.prepared != selected.prepared
                or selected.action != "send"
                or to_timestamp(now) >= to_timestamp(selected.lease_until)
            ):
                raise ApplicationLeaseLost()
            if await lanes.committed(connection, paid.prepared):
                await work.finish(
                    connection, selected.prepared.order_id, "done", DispatchCode.COMMITTED, now
                )
                await lanes.release(connection, selected.prepared.order_id)
                return False
            if not await lanes.owns(connection, paid.prepared):
                raise StoredDataError("Unknown paid operation has no subscription lane")
            await funding.require_current(connection, paid.reference)
            return True

    async def complete(
        self, selected: ApplicationClaim, result: CommandResult, *, now: datetime
    ) -> ApplicationOutcome:
        async with self.database.transaction() as connection:
            # A late reply still carries financial evidence. Keep it even if a
            # newer lease owns scheduling; never let it clear that newer claim.
            outcome = await outcomes.record(
                connection, selected.prepared.order_id, selected.customer_ref, result, now
            )
            if outcome.result.attempt.state == "committed":
                action, code = "done", DispatchCode.COMMITTED
                await lanes.release(connection, selected.prepared.order_id)
            elif outcome.result.operation_state == "rejected":
                action, code = "review", DispatchCode.REJECTED
                await lanes.release(connection, selected.prepared.order_id)
            else:
                action, code = "review", DispatchCode.AGGREGATE
            if await work.owns(connection, selected):
                await work.finish(connection, selected.prepared.order_id, action, code, now)
            elif action == "done":
                current = await work.get(connection, selected.prepared.order_id)
                if current["lease_token"] is None:
                    await work.finish(connection, selected.prepared.order_id, action, code, now)
            return outcome

    async def failed(
        self,
        selected: ApplicationClaim,
        code: DispatchCode,
        *,
        now: datetime,
        review: bool = False,
    ) -> bool:
        async with self.database.transaction() as connection:
            if not await work.owns(connection, selected):
                return False
            paid = await source.load(connection, selected.prepared.order_id, selected.customer_ref)
            if await lanes.committed(connection, paid.prepared):
                await work.finish(
                    connection, selected.prepared.order_id, "done", DispatchCode.COMMITTED, now
                )
                await lanes.release(connection, selected.prepared.order_id)
                return True
            current = await work.get(connection, selected.prepared.order_id)
            failures = current["failure_streak"] + 1
            delay = timedelta(seconds=min(300, 5 * 2 ** min(6, failures - 1)))
            await work.finish(
                connection,
                selected.prepared.order_id,
                "review" if review else "lookup",
                code,
                now + delay,
                failures=failures,
            )
            return True
