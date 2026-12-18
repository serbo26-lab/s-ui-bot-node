"""Native selection preserves old rich text and historical proposed form state."""

from datetime import timedelta

import pytest

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.models import GroupUnavailable
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.catalog.models import OfferMetadata
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.models import Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from tests.support.catalog_ledger import CatalogDrafts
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
    origin = await source(database)
    form_id = "f" * 32

    async def old_review(connection):
        await connection.execute(
            "INSERT INTO catalog_binding_forms(id,actor_id,origin_token,offer_key,"
            "base_revision,panel_id,profile_json,expires_at) "
            "VALUES(?,100,?,'example',1,'old-panel',?,?)",
            (form_id, origin.token, '{"id":"old-profile"}', to_timestamp(origin.expires_at)),
        )
        return Target(form_id, False, NOW + timedelta(hours=1), None)

    await inputs.begin(100, FEATURE, 1, old_review, now=NOW)
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await inputs.current(100, now=NOW) == before
    groups = GroupBindings(inputs, Reader(), "primary", clock=lambda: NOW)
    with pytest.raises(GroupUnavailable):
        await groups.get(form_id, 100)
    assert await content.get("welcome") == value
    assert await groups.binding("example") is None
    form = await groups.begin(origin, "example", 1, "Exact group", 2)
    assert await groups.save(form.id, 100, form.revision, 3) == "example"
    assert (await groups.binding("example")).group_name == "Exact group"
    assert (await content.snapshot("welcome")).revision == 1
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM content_edit_forms") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
