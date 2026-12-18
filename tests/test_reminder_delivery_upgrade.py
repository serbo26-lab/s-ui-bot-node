"""Pending notice/run storage appends without changing the existing panel or bot data."""

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_direct_message_upgrade import snapshot


async def test_schema43_upgrade_preserves_prior_tables_values_and_checksums(tmp_path, monkeypatch):
    database = Database(tmp_path / "prior.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:43])
        await migrations.migrate(database)
    content = ContentRepository(database)
    await content.seed({"reminders.notice.paid.before_1": RichText("")})
    before = await snapshot(database)
    with monkeypatch.context() as checked:
        checked.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:44])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {
        "reminder_generations",
        "reminder_runs",
        "reminder_run_items",
    }
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 44
