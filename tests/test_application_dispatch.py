"""Claims survive cancellation and unknown replies without repeating paid access."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.applications.dispatch import LEASE_DURATION, ApplicationDispatch
from sui_bot.applications.dispatch_models import ApplicationLeaseLost, DispatchCode
from sui_bot.applications.service import PaidApplicationService
from sui_bot.integrations.panel.errors import PanelCommandOutcomeUnknown, PanelError
from sui_bot.storage.errors import StoredDataError
from tests.application_fixtures import native_result, total
from tests.test_application_outcomes import negative
from tests.test_application_preparation import prepare
from tests.test_application_preparation import preparing as preparing
from tests.test_orders import NOW
from tests.test_orders import orders as orders
from tests.test_payment_evidence import verify


class Panel:
    def __init__(self, value):
        self.value = value
        self.calls = []
        self.send_error = None
        self.lookup_error = None

    async def execute_command(self, request):
        self.calls.append(("send", request))
        if self.send_error is not None:
            raise self.send_error
        return self.value

    async def command_status(self, request):
        self.calls.append(("lookup", request))
        if self.lookup_error is not None:
            raise self.lookup_error
        return self.value


@pytest.fixture
async def ready(preparing):
    await verify(preparing)
    preparing.application = await prepare(preparing)
    preparing.dispatch = ApplicationDispatch(preparing.orders.database)
    preparing.times = [NOW]
    preparing.panel = Panel(native_result(preparing.application, preparing.context))
    preparing.service = PaidApplicationService(
        preparing.dispatch, preparing.panel, clock=lambda: preparing.times[0]
    )
    return preparing


async def run(value):
    return await value.service.run(value.order.id, value.orders.customer)


async def claim(value, *, now=NOW):
    return await value.dispatch.claim(value.order.id, value.orders.customer, now=now)


async def state(value):
    async with (
        value.orders.database.connect() as connection,
        connection.execute(
            "SELECT * FROM paid_application_work WHERE order_id=?", (value.order.id,)
        ) as cursor,
    ):
        return dict(await cursor.fetchone())


async def lane_count(value):
    async with (
        value.orders.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM paid_application_lanes") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_exact_claim_is_committed_before_http_and_has_no_sql_writer(ready):
    original = ready.panel.execute_command

    async def checking(request):
        async with asyncio.timeout(5), ready.orders.database.transaction() as connection:
            async with connection.execute("SELECT * FROM paid_application_claims") as cursor:
                stored = await cursor.fetchone()
            assert stored["attempt_id"] == request.execution.attempt_id
            assert stored["action"] == "send"
        current = await state(ready)
        assert current["action"] == "lookup"
        assert current["lease_token"] == stored["token"]
        assert await lane_count(ready) == 1
        return await original(request)

    ready.panel.execute_command = checking
    outcome = await run(ready)
    assert outcome.settled_at == NOW
    assert ready.panel.calls == [("send", ready.application.request)]
    assert (await state(ready))["action"] == "done"
    assert await lane_count(ready) == 0
    assert await run(ready) is None
    assert len(ready.panel.calls) == 1


async def test_concurrent_workers_send_the_order_only_once(ready):
    one, two = await asyncio.gather(run(ready), run(ready))
    assert (one is None) != (two is None)
    assert len(ready.panel.calls) == 1
    assert await total(ready, "paid_application_settlements") == 1


async def test_lost_reply_is_recovered_by_the_saved_attempt_and_never_reposted(ready):
    ready.panel.send_error = PanelCommandOutcomeUnknown()
    assert await run(ready) is None
    current = await state(ready)
    assert current["action"] == "lookup"
    assert current["failure_streak"] == 1
    assert current["lease_token"] is None
    assert await lane_count(ready) == 1
    assert await run(ready) is None
    assert len(ready.panel.calls) == 1
    ready.times[0] += timedelta(seconds=5)
    outcome = await run(ready)
    assert outcome.settled_at == ready.times[0]
    assert ready.panel.calls == [
        ("send", ready.application.request),
        ("lookup", ready.application.request),
    ]
    assert await total(ready, "paid_application_commits") == 1


async def test_cancellation_after_send_retains_lease_and_recovers_real_decision(ready):
    ready.panel.send_error = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await run(ready)
    assert (await state(ready))["lease_token"] is not None
    assert await run(ready) is None
    ready.times[0] += LEASE_DURATION + timedelta(seconds=1)
    outcome = await run(ready)
    assert outcome.result == ready.panel.value
    assert [kind for kind, _ in ready.panel.calls] == ["send", "lookup"]


async def test_crash_before_post_and_scoped_404_require_review_instead_of_fresh_write(ready):
    first = await claim(ready)
    assert first.action == "send"
    ready.times[0] += LEASE_DURATION + timedelta(seconds=1)
    ready.panel.lookup_error = PanelError("resource_unavailable", status=404)
    assert await run(ready) is None
    current = await state(ready)
    assert current["action"] == "review"
    assert current["last_code"] == DispatchCode.NOT_FOUND
    assert await lane_count(ready) == 1
    assert [kind for kind, _ in ready.panel.calls] == ["lookup"]
    assert await run(ready) is None
    assert await total(ready, "paid_application_commits") == 0
    assert await total(ready, "commercial_order_holds") == 1


async def test_transport_failure_during_lookup_only_schedules_another_lookup(ready):
    await claim(ready)
    ready.times[0] += LEASE_DURATION
    ready.panel.lookup_error = PanelError("transport_error", retryable=True)
    assert await run(ready) is None
    assert (await state(ready))["action"] == "lookup"
    ready.times[0] += timedelta(seconds=5)
    ready.panel.lookup_error = None
    assert (await run(ready)).settled_at is not None
    assert [kind for kind, _ in ready.panel.calls] == ["lookup", "lookup"]


async def test_expired_or_superseded_claim_cannot_authorize_send(ready):
    first = await claim(ready)
    later = NOW + LEASE_DURATION
    with pytest.raises(ApplicationLeaseLost):
        await ready.dispatch.authorize_send(first, now=later)
    second = await claim(ready, now=later)
    assert second.action == "lookup"
    assert second.generation == first.generation + 1
    with pytest.raises(ApplicationLeaseLost):
        await ready.dispatch.authorize_send(first, now=later)
    forged = replace(second, action="send")
    with pytest.raises(ApplicationLeaseLost):
        await ready.dispatch.authorize_send(forged, now=later)
    assert ready.panel.calls == []


async def test_old_error_cannot_clear_a_newer_claim_or_its_schedule(ready):
    first = await claim(ready)
    second = await claim(ready, now=NOW + LEASE_DURATION)
    assert not await ready.dispatch.failed(first, DispatchCode.UNKNOWN, now=NOW + LEASE_DURATION)
    current = await state(ready)
    assert current["lease_token"] == second.token
    assert current["failure_streak"] == 0


async def test_late_valid_reply_is_saved_without_overwriting_newer_transport_owner(ready):
    first = await claim(ready)
    later = NOW + LEASE_DURATION
    second = await claim(ready, now=later)
    outcome = await ready.dispatch.complete(first, ready.panel.value, now=later)
    assert outcome.settled_at == later
    assert (await state(ready))["lease_token"] == second.token
    assert await lane_count(ready) == 0
    # A stale GET error cannot undo proof that arrived from the old POST.
    assert await ready.dispatch.failed(second, DispatchCode.NOT_FOUND, now=later, review=True)
    assert (await state(ready))["action"] == "done"
    assert (await state(ready))["lease_token"] is None


async def test_native_rejection_releases_lane_but_retains_paid_obligation(ready):
    ready.panel.value = native_result(ready.application, ready.context, rejected=True)
    outcome = await run(ready)
    assert outcome.settled_at is None
    assert (await state(ready))["action"] == "review"
    assert (await state(ready))["last_code"] == DispatchCode.REJECTED
    assert await lane_count(ready) == 0
    assert await total(ready, "paid_order_obligations") == 1
    assert await total(ready, "commercial_order_holds") == 1


async def test_financial_conflict_before_claim_never_contacts_panel(ready):
    await negative(ready)
    ready.times[0] += timedelta(seconds=2)
    assert await run(ready) is None
    assert ready.panel.calls == []
    assert (await state(ready))["last_code"] == DispatchCode.FUNDING
    assert await lane_count(ready) == 0


async def test_conflict_after_claim_is_rechecked_before_send(ready):
    selected = await claim(ready)
    await negative(ready)
    from sui_bot.applications.outcome_models import ApplicationFundingReview

    with pytest.raises(ApplicationFundingReview):
        await ready.dispatch.authorize_send(selected, now=NOW + timedelta(seconds=2))
    assert ready.panel.calls == []
    assert await lane_count(ready) == 1


async def test_known_financial_conflict_does_not_prevent_lookup_of_existing_commit(ready):
    await claim(ready)
    await negative(ready)
    ready.times[0] += LEASE_DURATION
    outcome = await run(ready)
    assert outcome.financial_review
    assert outcome.settled_at is None
    assert await total(ready, "paid_application_commits") == 1
    assert await total(ready, "commercial_order_holds") == 1
    assert [kind for kind, _ in ready.panel.calls] == ["lookup"]
    assert (await state(ready))["action"] == "done"


async def test_absent_work_is_corruption_and_cannot_reconstruct_send_permission(ready):
    async with ready.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER paid_application_work_no_delete")
        await connection.execute("DELETE FROM paid_application_work")
    with pytest.raises(StoredDataError, match="no durable transport work"):
        await run(ready)
    assert ready.panel.calls == []


async def test_native_sql_cannot_release_an_unknown_lane_or_reset_send_permission(ready):
    await claim(ready)
    async with ready.orders.database.connect() as connection:
        for statement in (
            "DELETE FROM paid_application_lanes",
            "UPDATE paid_application_work SET action='send'",
            "UPDATE paid_application_work SET action='done',lease_token=NULL,lease_until=NULL",
            "UPDATE paid_application_work SET generation=0",
            "UPDATE paid_application_claims SET action='send'",
            "DELETE FROM paid_application_claims",
        ):
            with pytest.raises(aiosqlite.IntegrityError):
                await connection.execute(statement)
            await connection.rollback()
    assert await lane_count(ready) == 1


async def test_result_write_failure_keeps_lookup_recovery_instead_of_retrying_post(ready):
    async with ready.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_decision BEFORE INSERT ON paid_application_decisions "
            "BEGIN SELECT RAISE(ABORT,'synthetic result failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await run(ready)
    assert (await state(ready))["action"] == "lookup"
    assert await total(ready, "paid_application_commits") == 0
    async with ready.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER fail_decision")
    ready.times[0] += LEASE_DURATION
    assert (await run(ready)).settled_at is not None
    assert [kind for kind, _ in ready.panel.calls] == ["send", "lookup"]
