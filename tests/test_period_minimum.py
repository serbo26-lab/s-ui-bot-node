"""One RUB floor for new terms without destroying existing rows or accepted orders."""

import pytest

from sui_bot.catalog.models import CatalogUnavailable, PeriodTerms
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.catalog.preview import OfferPreviews
from sui_bot.catalog.publication.models import PublicationUnavailable
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.orders.checkout.models import PurchaseUnavailable
from sui_bot.referrals.service import Referrals
from sui_bot.trials.basis import select
from sui_bot.trials.models import TrialUnavailable
from tests.test_catalog_publication import catalog as catalog
from tests.test_catalog_publication import preview
from tests.test_purchase_checkout import checkout as checkout
from tests.test_purchase_checkout import proposal


@pytest.mark.parametrize("price", [1, 99])
async def test_floor_on_creation_edit_enable_and_publish(catalog, price):
    current = await catalog.entries.get("example")
    terms = PeriodTerms(days=30, price_minor=price, quota_bytes=None)
    for operation in (catalog.drafts.add_period, catalog.drafts.edit_period):
        with pytest.raises(ValueError):
            await operation(
                "example",
                "month" if operation == catalog.drafts.edit_period else "new",
                terms,
                expected_revision=current.revision,
                enabled=True,
                now=catalog.clock.now,
            )
    async with catalog.database.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET price_minor=?", (price,))
    with pytest.raises(PublicationUnavailable):
        await preview(catalog)
    legacy = (await catalog.entries.get("example")).periods[0]
    values = PeriodValues.from_period(legacy).changed(enabled=False)
    with pytest.raises(ValueError):
        values.changed(enabled=True)
    with pytest.raises(ValueError):
        values.terms()
    assert values.capture(PeriodField.PRICE, "1,00").terms().price_minor == 100
    assert (await catalog.entries.get("example")).periods[0].terms.price_minor == price


@pytest.mark.parametrize("price", [1, 99, 100, 101, 12550])
async def test_catalog_checkout_and_trial_use_the_same_minimum(checkout, price):
    db = checkout.database
    checkout.service.pricing = Referrals(db)
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET price_minor=?", (price,))
    listing = await CatalogQueries(db).saleable("panel-one")
    views = OfferPreviews(db, checkout.panel, "panel-one")
    if price < 100:
        assert listing.total == 0
        with pytest.raises(CatalogUnavailable):
            await views.read("example", 0, sale_only=True)
        async with db.connect() as conn:
            with pytest.raises(TrialUnavailable):
                await select(conn, "panel-one")
        with pytest.raises(PurchaseUnavailable):
            await proposal(checkout)
        return
    assert listing.total == 1
    assert (await views.read("example", 0, sale_only=True)).page.periods
    async with db.connect() as conn:
        assert (await select(conn, "panel-one")).period.terms.price_minor == price
    reviewed = await proposal(checkout)
    saved = await checkout.service.confirm(checkout.origin, reviewed)
    assert saved.snapshot.charge.amount_minor == price
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET price_minor=1")
    assert (await checkout.ledger.active(checkout.customer.reference)).snapshot == saved.snapshot
