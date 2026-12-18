"""Purchase admission verifies current owner, group, trial and discount before reservation."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest

from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.orders.checkout.models import PurchaseProposal, PurchaseUnavailable, RetainedTrial
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.orders.models import ActiveOrderConflict, Charge, OrderConflict, OrderDisabled
from sui_bot.orders.targets import TrialWindow
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.support.order_ledger import OrderLedger
from tests.test_catalog_drafts import NOW
from tests.test_catalog_group_binding import Reader
from tests.test_catalog_publication import catalog as catalog
from tests.test_catalog_publication import preview as publication_preview


class Admission:
    def __init__(self):
        self.trial, self.available, self.calls, self.conversions = None, True, 0, []

    async def observe_trial(self, customer_ref, panel_key):
        self.calls += 1
        return self.trial

    def require_available(self, panel_key, *, convert_trial):
        self.conversions.append(convert_trial)
        if not self.available:
            raise PurchaseUnavailable()


class Pricing:
    def __init__(self):
        self.discount = 1000
        self.calls = 0

    async def charge(self, customer_ref, base_minor):
        self.calls += 1
        return Charge(base_minor=base_minor, discount_minor=self.discount)


async def customer_source(database, actor=100):
    navigation = NavigationRepository(database)
    view = await navigation.create(
        actor, actor, ViewState(route="catalog.purchase", actions={"confirm": {}}), now=NOW
    )
    await navigation.bind(view.token, actor, actor, 20, now=NOW)
    return await navigation.origin(view.token, actor, actor, now=NOW)


@pytest.fixture
async def checkout(catalog):
    await catalog.service.confirm(catalog.origin, await publication_preview(catalog))
    customer = await CustomerRepository(catalog.database).observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Test"), NOW
    )
    panel, pricing, clock = Reader(), Pricing(), SimpleNamespace(now=NOW, allowed=True)
    panel.group = panel.group.model_copy(update={"node_ids": (1,)})
    admission = Admission()
    service = PurchaseCheckout(
        catalog.database,
        panel,
        "panel-one",
        pricing,
        lambda actor: actor == 100 and clock.allowed,
        admission=admission,
        clock=lambda: clock.now,
    )
    return SimpleNamespace(
        database=catalog.database,
        catalog=catalog,
        panel=panel,
        admission=admission,
        pricing=pricing,
        clock=clock,
        service=service,
        origin=await customer_source(catalog.database),
        customer=customer,
        ledger=OrderLedger(catalog.database),
    )


def trial(checkout, *, owner=None, fingerprint="a" * 64):
    return RetainedTrial(
        customer_ref=owner or checkout.customer.reference,
        panel_key="panel-one",
        client_id=10,
        client_name="new-trial-client",
        window=TrialWindow(
            client_fingerprint=fingerprint,
            expiry=int(checkout.clock.now.timestamp()) + 3600,
            retention_days=10,
        ),
    )


async def proposal(checkout):
    return await checkout.service.preview(checkout.origin, "example", "month")


async def test_preview_has_no_order_and_confirm_reserves_exact_reviewed_purchase(checkout):
    reviewed = await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None
    assert reviewed.charge.amount_minor == 9000
    order = await checkout.service.confirm(checkout.origin, reviewed)
    assert order.snapshot == reviewed.snapshot()
    assert order.snapshot.target.client_id is None
    assert order.customer_ref == checkout.customer.reference
    assert checkout.panel.calls == 2
    assert checkout.admission.calls == 2
    assert checkout.pricing.calls == 2


async def test_only_new_bot_trial_fact_can_select_an_existing_conversion_target(checkout):
    retained = trial(checkout)
    checkout.admission.trial = retained
    reviewed = await proposal(checkout)
    saved = await checkout.service.confirm(checkout.origin, reviewed)
    assert saved.snapshot.target.client_id == retained.client_id
    assert saved.snapshot.target.client_name == retained.client_name
    assert saved.snapshot.target.client_fingerprint == retained.window.client_fingerprint
    assert reviewed.trial == retained
    assert checkout.admission.conversions == [True, True]


async def test_another_customers_new_trial_cannot_select_a_conversion_target(checkout):
    checkout.admission.trial = trial(checkout, owner="other-customer")
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_another_local_panel_key_cannot_supply_a_native_trial_client(checkout):
    checkout.admission.trial = trial(checkout).model_copy(update={"panel_key": "another"})
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_copied_boolean_discount_is_not_serialized_into_an_integer_charge(checkout):
    async def invalid(customer, base):
        return Charge(base_minor=base).model_copy(update={"discount_minor": True})

    from pydantic import ValidationError

    checkout.pricing.charge = invalid
    with pytest.raises(ValidationError):
        await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None


@pytest.mark.parametrize("has_trial", [False, True])
async def test_unavailable_application_policy_cannot_authorize_new_money(checkout, has_trial):
    checkout.admission.available = False
    if has_trial:
        checkout.admission.trial = trial(checkout)
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)
    assert checkout.pricing.calls == 0
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_changed_discount_after_preview_requires_another_review(checkout):
    reviewed = await proposal(checkout)
    checkout.pricing.discount = 2000
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_changed_group_or_trial_after_preview_cannot_silently_change_the_order(checkout):
    reviewed = await proposal(checkout)
    checkout.panel.group = checkout.panel.group.model_copy(update={"node_ids": (2,)})
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_new_trial_between_preview_and_confirmation_does_not_create_new_client_order(
    checkout,
):
    reviewed = await proposal(checkout)
    checkout.admission.trial = trial(checkout)
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


@pytest.mark.parametrize("disabled", ["offer", "period"])
async def test_hidden_offer_and_disabled_period_are_rejected_before_remote_io(checkout, disabled):
    async with checkout.database.transaction() as connection:
        if disabled == "offer":
            await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='example'")
        else:
            await connection.execute(
                "UPDATE catalog_periods SET enabled=0 WHERE offer_key='example'"
            )
    expected = CatalogUnavailable if disabled == "offer" else PurchaseUnavailable
    with pytest.raises(expected):
        await proposal(checkout)
    assert checkout.panel.calls == 0


async def test_price_edit_during_remote_read_cannot_bypass_atomic_local_revalidation(checkout):
    reviewed = await proposal(checkout)

    async def change():
        async with checkout.database.transaction() as connection:
            await connection.execute(
                "UPDATE catalog_periods SET price_minor=price_minor+1 WHERE offer_key='example'"
            )

    checkout.panel.hook = change
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_source_expiry_during_read_prevents_reservation(checkout):
    reviewed = await proposal(checkout)

    async def expire():
        checkout.clock.now = checkout.origin.expires_at + timedelta(seconds=1)

    checkout.panel.hook = expire
    with pytest.raises(NavigationUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_parallel_same_confirmation_replays_one_order_without_second_invoice_slot(checkout):
    reviewed = await proposal(checkout)
    results = await asyncio.gather(
        *(checkout.service.confirm(checkout.origin, reviewed) for _ in range(5))
    )
    assert len({order.id for order in results}) == 1


async def test_parallel_independent_previews_cannot_reserve_two_orders(checkout):
    first, second = await asyncio.gather(proposal(checkout), proposal(checkout))
    results = await asyncio.gather(
        checkout.service.confirm(checkout.origin, first),
        checkout.service.confirm(checkout.origin, second),
        return_exceptions=True,
    )
    assert sum(isinstance(item, ActiveOrderConflict) for item in results) == 1
    assert sum(not isinstance(item, Exception) for item in results) == 1


async def test_saved_replay_needs_no_panel_and_keeps_original_terms_after_visibility_change(
    checkout,
):
    from sui_bot.features.models import Feature

    saved_proposal = await proposal(checkout)
    saved = await checkout.service.confirm(checkout.origin, saved_proposal)
    from sui_bot.features.repository import FeatureRepository

    features = FeatureRepository(checkout.database)
    state = await features.get()
    await features.configure(Feature.CATALOG, False, expected_revision=state.revision)
    checkout.panel.failure = PanelError("unavailable", retryable=True)
    calls = checkout.panel.calls
    assert await checkout.service.confirm(checkout.origin, saved_proposal) == saved
    assert checkout.panel.calls == calls


async def test_saved_key_with_changed_payload_still_conflicts(checkout):
    reviewed = await proposal(checkout)
    await checkout.service.confirm(checkout.origin, reviewed)
    changed = reviewed.model_copy(update={"charge": Charge(base_minor=10000, discount_minor=2000)})
    with pytest.raises(OrderConflict):
        await checkout.service.confirm(checkout.origin, changed)


async def test_current_purchase_flag_is_rechecked_after_remote_calls(checkout):
    from sui_bot.features.models import Feature
    from sui_bot.features.repository import FeatureRepository

    reviewed = await proposal(checkout)

    async def disable():
        repository = FeatureRepository(checkout.database)
        state = await repository.get()
        await repository.configure(Feature.CATALOG, False, expected_revision=state.revision)

    checkout.panel.hook = disable
    with pytest.raises(OrderDisabled):
        await checkout.service.confirm(checkout.origin, reviewed)


async def test_proposal_serialization_keeps_source_and_reviewed_details_through_restart(checkout):
    reviewed = await proposal(checkout)
    replay = PurchaseProposal.model_validate_json(reviewed.model_dump_json())
    assert replay == reviewed
    assert (await checkout.service.confirm(checkout.origin, replay)).snapshot == reviewed.snapshot()


async def test_unknown_actor_or_foreign_source_cannot_borrow_purchase_preview(checkout):
    reviewed = await proposal(checkout)
    stranger = await customer_source(checkout.database, 200)
    with pytest.raises(NavigationUnavailable):
        await checkout.service.confirm(stranger, reviewed)
    checkout.clock.allowed = False
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)


async def test_trial_converted_elsewhere_is_not_reused_as_a_trial_target(checkout):
    checkout.admission.trial = trial(checkout)
    reviewed = await proposal(checkout)
    checkout.admission.trial = None
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_failed_native_read_never_uses_an_alternative_endpoint(checkout):
    checkout.panel.failure = PanelError("group_unavailable", status=200)
    with pytest.raises(PanelError):
        await proposal(checkout)
    assert checkout.admission.calls == 0
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_cancellation_during_revalidation_never_creates_order_or_hold(checkout):
    reviewed = await proposal(checkout)
    checkout.panel.failure = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_other_writer_can_commit_during_both_preview_and_confirmation_reads(checkout):
    async with checkout.database.transaction() as connection:
        await connection.execute("CREATE TABLE checkout_write_proof(n INTEGER)")

    async def write():
        async def change():
            async with checkout.database.transaction() as connection:
                await connection.execute("INSERT INTO checkout_write_proof(n) VALUES(1)")

        await asyncio.wait_for(change(), timeout=2)

    checkout.panel.hook = write
    reviewed = await proposal(checkout)
    saved = await checkout.service.confirm(checkout.origin, reviewed)
    assert saved.snapshot == reviewed.snapshot()
    async with (
        checkout.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM checkout_write_proof") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 2
