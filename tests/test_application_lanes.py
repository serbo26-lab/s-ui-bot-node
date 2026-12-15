"""Late-paid siblings share a subscription lane, not a process-local mutex."""

from datetime import timedelta
from types import SimpleNamespace

from sui_bot.applications.dispatch import LEASE_DURATION, ApplicationDispatch
from sui_bot.orders.models import OrderKind
from tests.application_fixtures import native_result
from tests.reconciliation_fixtures import system
from tests.test_application_preparation import context_for
from tests.test_application_preparation import preparing as preparing
from tests.test_orders import NOW, reserve, snapshot
from tests.test_orders import orders as orders
from tests.test_payment_evidence import MERCHANT, OTHER, Reader, observation, verify


async def paid_pair(value, subscription):
    context = system(value, reader=Reader(observation(value, status="CANCELED")))
    await context.service.run(value.reference.expected.transaction_id)
    second = await reserve(
        value.orders,
        kind=OrderKind.RENEW,
        request="b" * 32,
        purchased=snapshot(OrderKind.RENEW, subscription=subscription),
    )
    reference = await value.ledger.register(
        second.id, value.orders.customer, OTHER, MERCHANT, now=NOW + timedelta(seconds=2)
    )
    newer = SimpleNamespace(orders=value.orders, order=second, reference=reference)
    await value.ledger.verify(
        second.id,
        value.orders.customer,
        Reader(observation(newer)),
        now=NOW + timedelta(seconds=3),
    )
    await verify(value, now=NOW + timedelta(seconds=4))
    now = NOW + timedelta(seconds=5)
    one = await value.applications.prepare_initial(
        value.order.id, value.orders.customer, value.context, now=now
    )
    two = await value.applications.prepare_initial(
        second.id, value.orders.customer, context_for(second), now=now
    )
    return one, two, now


async def test_expired_transport_lease_does_not_allow_paid_sibling_to_steal_lane(preparing):
    first, second, now = await paid_pair(preparing, "subscription-one")
    dispatch = ApplicationDispatch(preparing.orders.database)
    claimed = await dispatch.claim(first.order_id, preparing.orders.customer, now=now)
    assert claimed.action == "send"
    assert await dispatch.claim(second.order_id, preparing.orders.customer, now=now) is None
    later = now + LEASE_DURATION
    assert await dispatch.claim(second.order_id, preparing.orders.customer, now=later) is None
    recovered = await dispatch.claim(first.order_id, preparing.orders.customer, now=later)
    assert recovered.action == "lookup"
    await dispatch.complete(claimed, native_result(first, preparing.context, now=now), now=later)
    next_claim = await dispatch.claim(second.order_id, preparing.orders.customer, now=later)
    assert next_claim.action == "send"
    # Serialization is not permission to silently rebase a paid quote. The
    # native fence rejects this stale basis until a separate reviewed attempt.
    assert next_claim.prepared.request.execution.expected_revision == 4
    current = preparing.context.model_copy(
        update={"access": preparing.context.access.model_copy(update={"revision": 5})}
    )
    rejection = native_result(second, current, rejected=True, now=later)
    outcome = await dispatch.complete(next_claim, rejection, now=later)
    assert outcome.settled_at is None
    assert outcome.result.attempt.before_revision == 5


async def test_different_subscriptions_have_independent_application_lanes(preparing):
    first, second, now = await paid_pair(preparing, "subscription-two")
    dispatch = ApplicationDispatch(preparing.orders.database)
    one = await dispatch.claim(first.order_id, preparing.orders.customer, now=now)
    two = await dispatch.claim(second.order_id, preparing.orders.customer, now=now)
    assert one.action == two.action == "send"
    assert one.token != two.token
    assert (
        one.prepared.request.command.subscription_id != two.prepared.request.command.subscription_id
    )
