"""Adding group mapping preserves an existing period prompt and all saved draft terms."""

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.catalog.periods.interaction import FEATURE, PeriodEdits
from sui_bot.catalog.periods.store import cancel_context
from sui_bot.catalog.periods.values import PeriodField
from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


async def test_schema19_period_prompt_and_rich_catalog_survive_group_schema_upgrade(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema19.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:19])
        await migrations.migrate(database)
    drafts = CatalogDrafts(database)
    metadata = OfferMetadata(
        title="Retained public title", description=RichText("Retained", (Entity("bold", 0, 8),))
    )
    await drafts.create("example", metadata, now=NOW)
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
    edits = PeriodEdits(inputs)
    form = await edits.begin(
        await source(database), "example", 2, 1, period_key="retained", now=NOW
    )
    form = await edits.select(form.id, 100, form.revision, 2, PeriodField.DAYS, now=NOW)
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await inputs.current(100, now=NOW) == before
    assert await drafts.get("example") == expected
    assert (await PeriodEdits(inputs).get(form.id, 100, now=NOW)).selected == PeriodField.DAYS
    changed = (await edits.capture(before, "60", 3, now=NOW)).form
    await edits.save(changed.id, 100, changed.revision, 4, now=NOW)
    saved = await drafts.get("example")
    assert saved.metadata == metadata
    assert saved.periods[0].key == "retained"
    assert saved.periods[0].terms.days == 60
    assert saved.periods[0].terms.price_minor == expected.periods[0].terms.price_minor
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM catalog_group_bindings") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
