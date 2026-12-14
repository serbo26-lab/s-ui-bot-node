"""Purchase admission verifies current owner, group, trial and discount before reservation."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest

from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import Page, SubscriptionSummary
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.orders.checkout.models import PurchaseProposal, PurchaseUnavailable
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.orders.models import ActiveOrderConflict, Charge, OrderConflict, OrderDisabled
from sui_bot.orders.repository import OrderLedger
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_catalog_drafts import NOW
from tests.test_catalog_group_binding import Reader
from tests.test_catalog_publication import catalog as catalog
from tests.test_catalog_publication import preview as publication_preview


class Panel(Reader):
    def __init__(self):
        super().__init__()
        self.reads = ("access_profiles.get", "subscriptions.list")
        self.commands = ("provision", "convert_trial")
        self.pages = [Page[SubscriptionSummary](items=(), next_cursor=None)]
        self.list_calls = 0

    async def capabilities(self):
        value = await super().capabilities()
        return value.model_copy(update={"commands": self.commands})

    async def subscriptions(self, customer_ref, *, limit=20, cursor=None):
        self.list_calls += 1
        index = 0 if cursor is None else int(cursor)
        return self.pages[min(index, len(self.pages) - 1)]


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
    panel, pricing, clock = Panel(), Pricing(), SimpleNamespace(now=NOW, allowed=True)
    service = PurchaseCheckout(
        catalog.database,
        panel,
        "panel-one",
        pricing,
        lambda actor: actor == 100 and clock.allowed,
        clock=lambda: clock.now,
    )
    return SimpleNamespace(
        database=catalog.database,
        catalog=catalog,
        panel=panel,
        pricing=pricing,
        clock=clock,
        service=service,
        origin=await customer_source(catalog.database),
        customer=customer,
        ledger=OrderLedger(catalog.database),
    )


def subscription(checkout, *, identifier="trial-one", kind="trial", owner=None, revision=1):
    return SubscriptionSummary(
        id=identifier,
        customer_ref=owner or checkout.customer.reference,
        display_name="Existing access",
        access_profile_id="group-one",
        revision=revision,
        kind=kind,
        enabled=False,
        expires_at=NOW - timedelta(days=1),
        access_state="expired",
    )


async def proposal(checkout):
    return await checkout.service.preview(checkout.origin, "example", "month")


async def test_preview_has_no_order_and_confirm_reserves_exact_reviewed_purchase(checkout):
    reviewed = await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None
    assert reviewed.charge.amount_minor == 9000
    order = await checkout.service.confirm(checkout.origin, reviewed)
    assert order.snapshot == reviewed.snapshot()
    assert order.snapshot.subscription_id is None
    assert order.customer_ref == checkout.customer.reference
    assert checkout.panel.calls == 2
    assert checkout.panel.list_calls == 2
    assert checkout.pricing.calls == 2


async def test_expired_disabled_trial_is_preserved_instead_of_creating_another_client(checkout):
    trial = subscription(checkout)
    checkout.panel.pages = [Page[SubscriptionSummary](items=(trial,), next_cursor=None)]
    reviewed = await proposal(checkout)
    saved = await checkout.service.confirm(checkout.origin, reviewed)
    assert saved.snapshot.subscription_id == trial.id
    assert saved.snapshot.subscription_revision == trial.revision
    assert reviewed.trial == trial


async def test_existing_paid_access_is_not_mistaken_for_a_trial_conversion(checkout):
    paid = subscription(checkout, kind="paid")
    checkout.panel.pages = [Page[SubscriptionSummary](items=(paid,), next_cursor=None)]
    assert (await proposal(checkout)).trial is None


async def test_trial_on_later_owned_page_is_discovered_without_full_client_credentials(checkout):
    paid = subscription(checkout, identifier="paid-one", kind="paid")
    trial = subscription(checkout)
    checkout.panel.pages = [
        Page[SubscriptionSummary](items=(paid,), next_cursor="1"),
        Page[SubscriptionSummary](items=(trial,), next_cursor=None),
    ]
    assert (await proposal(checkout)).trial == trial
    assert checkout.panel.list_calls == 2


@pytest.mark.parametrize("problem", ["foreign_owner", "duplicate", "multiple_trials", "loop"])
async def test_ambiguous_or_malformed_owned_subscription_directory_fails_closed(checkout, problem):
    trial = subscription(checkout)
    if problem == "foreign_owner":
        items = (subscription(checkout, owner="someone-else"),)
    elif problem == "duplicate":
        items = (trial, trial)
    elif problem == "multiple_trials":
        items = (trial, subscription(checkout, identifier="trial-two"))
    else:
        items = ()
    cursor = "1" if problem == "loop" else None
    checkout.panel.pages = [Page[SubscriptionSummary](items=items, next_cursor=cursor)]
    with pytest.raises(PurchaseUnavailable):
        await proposal(checkout)
    assert await checkout.ledger.active(checkout.customer.reference) is None


@pytest.mark.parametrize("trial", [False, True])
async def test_unimplemented_entitlement_command_cannot_authorize_taking_a_new_payment(
    checkout, trial
):
    checkout.panel.commands = ()
    if trial:
        checkout.panel.pages = [
            Page[SubscriptionSummary](items=(subscription(checkout),), next_cursor=None)
        ]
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
    checkout.panel.profile = checkout.panel.profile.model_copy(update={"revision": 2})
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_new_trial_between_preview_and_confirmation_does_not_create_new_client_order(
    checkout,
):
    reviewed = await proposal(checkout)
    checkout.panel.pages = [
        Page[SubscriptionSummary](items=(subscription(checkout),), next_cursor=None)
    ]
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
    checkout.panel.pages = [
        Page[SubscriptionSummary](items=(subscription(checkout),), next_cursor=None)
    ]
    reviewed = await proposal(checkout)
    converted = subscription(checkout, kind="paid", revision=2)
    checkout.panel.pages = [Page[SubscriptionSummary](items=(converted,), next_cursor=None)]
    with pytest.raises(PurchaseUnavailable):
        await checkout.service.confirm(checkout.origin, reviewed)
    assert await checkout.ledger.active(checkout.customer.reference) is None


async def test_unavailable_read_capability_never_uses_an_alternative_endpoint(checkout):
    checkout.panel.reads = ("access_profiles.get",)
    with pytest.raises(PanelError, match="read_not_supported"):
        await proposal(checkout)
    assert checkout.panel.list_calls == 0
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
