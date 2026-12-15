"""Catalog-backed native cards need neither old payment history nor client enrollment."""

import pytest
from pydantic import ValidationError

from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.subscriptions.catalog import CatalogChanged, CustomerSubscriptions
from sui_bot.subscriptions.reading import SubscriptionUnavailable
from tests.native_panel_fixtures import detail, summary
from tests.test_catalog_markers import catalog as catalog
from tests.test_native_subscription_reads import Panel


async def count_customers(database):
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM customers") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_first_card_and_arrows_include_all_owned_manual_access_without_registering(catalog):
    markers, drafts = catalog
    cards = [summary(id=value, desc="TGID=100 PLAN=sample MANUAL=1") for value in range(10, 17)]
    panel = Panel(list(reversed(cards)), detail(desc="TGID=100 PLAN=sample"))
    service = CustomerSubscriptions(panel, markers)
    first = await service.read(100)
    assert first.access.client.name == "example-client"
    assert first.offer_title == "Title sample"
    assert (first.position, first.total, first.previous_id, first.next_id) == (1, 7, None, 11)
    assert panel.calls == ["list", 10]
    panel.selected = NativeClient.model_validate(
        detail(id=13, desc="TGID=100 PLAN=sample MANUAL=1")
    )
    middle = await service.read(100, 13)
    assert (middle.position, middle.total, middle.previous_id, middle.next_id) == (4, 7, 12, 14)
    assert await count_customers(drafts.database) == 0


async def test_hidden_historical_plan_and_disabled_expired_access_remain_visible(catalog):
    markers, drafts = catalog
    await markers.add("Old_PLAN", "sample")
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden' WHERE key='sample'")
    values = {"desc": "TGID=100 PLAN=Old_PLAN", "enable": False, "expiry": 1}
    card = await CustomerSubscriptions(Panel([summary(**values)], detail(**values)), markers).read(
        100
    )
    assert card.offer_title == "Title sample"
    assert card.access.client.enable is False
    assert card.access.client.expiry == 1


@pytest.mark.parametrize(
    "desc",
    [
        "",
        "TGID=100",
        "TGID=100 PLAN=unknown",
        "TGID=200 PLAN=sample",
        "TEST TGID=100 PLAN=sample",
        "TGID=100 PLAN=sample TGID=200",
    ],
)
async def test_unmatched_old_trial_or_other_owner_does_not_become_a_managed_card(catalog, desc):
    markers, _ = catalog
    panel = Panel([summary(desc=desc)], detail(desc=desc))
    assert await CustomerSubscriptions(panel, markers).read(100) is None
    assert panel.calls == ["list"]


async def test_current_owner_change_after_list_is_denied_instead_of_disclosing_old_card(catalog):
    markers, _ = catalog
    panel = Panel([summary(desc="TGID=100 PLAN=sample")], detail(desc="TGID=200 PLAN=sample"))
    service = CustomerSubscriptions(panel, markers)
    with pytest.raises(SubscriptionUnavailable):
        await service.read(100)
    assert panel.calls == ["list", 10]


async def test_stale_explicit_client_never_falls_back_to_first_owned_access(catalog):
    markers, _ = catalog
    panel = Panel(
        [summary(desc="TGID=100 PLAN=sample")], detail(id=20, desc="TGID=200 PLAN=sample")
    )
    service = CustomerSubscriptions(panel, markers)
    with pytest.raises(SubscriptionUnavailable):
        await service.read(100, 20)
    assert panel.calls == ["list", 20]


async def test_list_detail_disagreement_requires_refresh_without_guessing_an_adjacent_card(catalog):
    markers, _ = catalog
    panel = Panel([], detail(desc="TGID=100 PLAN=sample"))
    service = CustomerSubscriptions(panel, markers)
    with pytest.raises(CatalogChanged):
        await service.read(100, 10)


async def test_alias_or_title_change_during_native_read_requires_a_fresh_card(catalog):
    markers, drafts = catalog
    panel = Panel([summary(desc="TGID=100 PLAN=sample")], detail(desc="TGID=100 PLAN=sample"))
    original = panel.client

    async def changed(identifier):
        # A separate SQL writer during native I/O proves no bot write lock spans
        # the panel request. The old selection must not be silently relabelled.
        await markers.add("legacy", "sample")
        return await original(identifier)

    panel.client = changed
    service = CustomerSubscriptions(panel, markers)
    with pytest.raises(CatalogChanged):
        await service.read(100)
    assert await count_customers(drafts.database) == 0


@pytest.mark.parametrize("actor,client", [(True, None), (0, None), (100, True), (100, 0)])
async def test_invalid_actor_or_client_is_rejected_before_native_requests(catalog, actor, client):
    markers, _ = catalog
    panel = Panel()
    service = CustomerSubscriptions(panel, markers)
    with pytest.raises((ValueError, ValidationError)):
        await service.read(actor, client)
    assert panel.calls == []
