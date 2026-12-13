"""Schema 21 preserves native content and an unfinished schema-20 group confirmation."""

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.catalog.models import OfferMetadata
from sui_bot.catalog.repository import CatalogDrafts
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source
from tests.test_catalog_group_binding import Reader


async def test_group_confirmation_and_formatted_welcome_survive_text_editor_upgrade(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema20.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:20])
        await migrations.migrate(database)
    content = ContentRepository(database)
    value = RichText("Retained {bot_name}", (Entity("bold", 0, 8),))
    await content.seed({"welcome": value})
    drafts = CatalogDrafts(database)
    await drafts.create("example", OfferMetadata(title="Public name"), now=NOW)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    groups = GroupBindings(inputs, Reader(), "panel-one", clock=lambda: NOW)
    form = await groups.begin(await source(database), "example", 1, "group-one", 1)
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await inputs.current(100, now=NOW) == before
    assert (await groups.get(form.id, 100)).profile == form.profile
    assert await content.get("welcome") == value
    assert await groups.save(form.id, 100, form.revision, 2) == "example"
    assert (await groups.binding("example")).profile_id == "group-one"
    assert (await content.snapshot("welcome")).revision == 1
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM content_edit_forms") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
