"""Adding trial history preserves the complete existing bot schema and data."""

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_direct_message_upgrade import snapshot


async def test_schema37_upgrade_preserves_prior_definitions_rows_and_checksums(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "existing.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:37])
        await migrations.migrate(database)
    content = ContentRepository(database)
    await content.seed({"welcome": RichText("Existing welcome"), "trial.title": RichText("")})
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:38])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 38
    assert set(after) - set(before) == {"trial_settings", "trial_grants"}
    assert after["trial_grants"][1] == []
    assert (await content.get("welcome")).text == "Existing welcome"
    assert await content.get("trial.title") == RichText("")
