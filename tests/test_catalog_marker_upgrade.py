"""Bot schema36 keeps existing commercial facts and native selection history unchanged."""

import aiosqlite
import pytest

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.catalog.models import OfferMetadata
from sui_bot.storage import migrations
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_native_group_upgrade import rows
from tests.test_orders import NOW, order_setup, reserve


@pytest.mark.parametrize("interrupted", [False, True])
async def test_upgrade36_preserves_orders_catalog_and_checksums_then_allows_canonical_markers(
    tmp_path, monkeypatch, interrupted
):
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:35])
        setup = await order_setup(tmp_path / "schema35.sqlite")
    await reserve(setup)
    database = setup.database
    tables = (
        "commercial_orders",
        "commercial_order_holds",
        "catalog_offers",
        "catalog_periods",
        "catalog_native_group_bindings",
    )
    before = {name: await rows(database, "SELECT * FROM " + name) for name in tables}
    history = await rows(database, "SELECT * FROM schema_migrations ORDER BY version")
    if interrupted:
        version = migrations.MIGRATIONS[35]
        failed = migrations.Migration(36, version.statements + ("SELECT missing_field",))
        with monkeypatch.context() as failure:
            failure.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:35] + (failed,))
            with pytest.raises(aiosqlite.OperationalError):
                await migrations.migrate(database)
        assert await rows(database, "SELECT * FROM schema_migrations ORDER BY version") == history
        assert (
            await rows(database, "SELECT name FROM sqlite_master WHERE name='catalog_plan_markers'")
            == []
        )
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert (await rows(database, "SELECT * FROM schema_migrations ORDER BY version"))[
        :35
    ] == history
    assert {name: await rows(database, "SELECT * FROM " + name) for name in tables} == before
    markers = CatalogMarkers(database)
    assert {value.marker: value.offer_key for value in await markers.read()} == {
        "example": "example",
        "another": "another",
    }
    await CatalogDrafts(database).create("new_offer", OfferMetadata(title="New offer"), now=NOW)
    assert (
        next(value.offer_key for value in await markers.read() if value.marker == "new_offer")
        == "new_offer"
    )
    assert await rows(database, "PRAGMA integrity_check") == [("ok",)]
