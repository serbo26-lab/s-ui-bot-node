"""Direct schema-21 upgrade retains published text and its pending editor receipt."""

from sui_bot.content.editing.interaction import FEATURE, TextEdits
from sui_bot.content.editing.store import cancel_context
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.information.models import Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


async def test_information_upgrade_preserves_published_text_and_pending_native_preview(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema21.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:21])
        await migrations.migrate(database)
    content = ContentRepository(database)
    original = RichText("Existing welcome", (Entity("italic", 0, 8),))
    await content.seed({"welcome": original})
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    edits = TextEdits(inputs)
    await edits.begin(await source(database), "welcome", 1, expected_revision=1, now=NOW)
    staged = await edits.capture(
        await inputs.current(100, now=NOW), RichText("Next welcome"), 2, now=NOW
    )
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await content.get("welcome") == original
    assert await inputs.current(100, now=NOW) == before
    assert await edits.get(staged.form.id, 100, now=NOW) == staged.form
    assert (await InformationRepository(database).get()).visibility == Visibility(
        enabled=False, feedback_enabled=True
    )
    assert await edits.save(staged.form.id, 100, staged.form.revision, 3, now=NOW) == "welcome"
    assert (await content.get("welcome")).text == "Next welcome"
