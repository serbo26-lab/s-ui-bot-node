"""Schema 18 metadata input and catalog survive the additive period-form upgrade."""

from sui_bot.catalog.editing.interaction import FEATURE, CatalogEdits
from sui_bot.catalog.editing.models import EditField
from sui_bot.catalog.editing.store import cancel_context
from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


async def test_schema18_catalog_and_pending_metadata_edit_survive_period_upgrade(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema18.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:18])
        await migrations.migrate(database)
    drafts = CatalogDrafts(database)
    await drafts.create("example", OfferMetadata(title="Retained tariff"), now=NOW)
    await drafts.add_period(
        "example",
        "retained",
        PeriodTerms(days=45, price_minor=11250, quota_bytes=None),
        expected_revision=1,
        now=NOW,
    )
    expected = await drafts.get("example")
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    edits = CatalogEdits(inputs)
    form = await edits.begin(
        await source(database),
        EditField.DESCRIPTION,
        1,
        offer_key="example",
        expected_revision=2,
        now=NOW,
    )
    context = await inputs.current(100, now=NOW)
    body = RichText("Retained formatted preview", (Entity("bold", 0, 8),))
    form = (await edits.capture(context, body, 2, now=NOW)).form
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    restored = CatalogEdits(inputs)
    assert await inputs.current(100, now=NOW) == before
    assert (await restored.get(form.id, 100, now=NOW)).value == body
    assert await drafts.get("example") == expected
    await restored.save(form.id, 100, form.revision, 3, now=NOW)
    saved = await drafts.get("example")
    assert saved.metadata.description == body
    assert saved.periods == expected.periods
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM catalog_period_forms") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
