"""Schema 24 preserves the existing information switch and an unfinished link confirmation."""

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.information.editing.interaction import FEATURE, LinkEdits
from sui_bot.information.editing.models import LinkRequest
from sui_bot.information.editing.store import cancel_context
from sui_bot.information.models import Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source
from tests.test_information_link_forms import capture


async def test_direct_upgrade_keeps_information_and_link_preview(tmp_path, monkeypatch):
    database = Database(tmp_path / "schema23.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:23])
        await migrations.migrate(database)
    information = InformationRepository(database)
    await information.configure(
        Visibility(enabled=True, feedback_enabled=False), expected_revision=1
    )
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    edits = LinkEdits(inputs)
    await edits.begin(await source(database), LinkRequest(action="create", revision=2), 1, now=NOW)
    await capture(edits, "Existing input", 2)
    form = (await capture(edits, "https://documents.example.test/document", 3)).form
    before = await inputs.current(100, now=NOW)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await inputs.current(100, now=NOW) == before
    assert await edits.get(form.id, 100, now=NOW) == form
    policy = await FeatureRepository(database).get()
    assert policy.enabled(Feature.INFORMATION)
    assert (await information.get()).visibility.feedback_enabled is False
    result = await edits.save(form.id, 100, form.revision, 4, now=NOW)
    assert (await information.get()).links[0].id == result
    assert (await FeatureRepository(database).get()).enabled(Feature.INFORMATION)
