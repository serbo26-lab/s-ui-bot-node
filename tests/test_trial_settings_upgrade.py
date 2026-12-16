"""Append trial forms while preserving every previously applied table and SQL text."""

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_direct_message_upgrade import snapshot


async def test_schema40_upgrade_preserves_all_prior_rows_and_migration_checksums(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "prior.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:40])
        await migrations.migrate(database)
    content = ContentRepository(database)
    await content.seed({"trial.description": RichText(""), "welcome": RichText("Edited copy")})
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:41])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"trial_settings_forms"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 41
    assert await content.get("trial.description") == RichText("")
