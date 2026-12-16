"""Append one shared bot policy without changing earlier data or SQL content."""

import pytest

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.reminders.models import Policy
from sui_bot.reminders.settings import ReminderSettings, SettingsUnavailable
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_direct_message_upgrade import snapshot


async def test_schema41_upgrade_preserves_every_previous_definition_row_and_checksum(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "prior.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:41])
        await migrations.migrate(database)
    content = ContentRepository(database)
    await content.seed({"reminders.title": RichText(""), "welcome": RichText("Edited copy")})
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:42])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"reminder_settings"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 42
    stored = await ReminderSettings(database).read()
    assert stored.policy == Policy()
    assert stored.revision == 1
    await content.seed({"reminders.title": RichText("Default")})
    assert await content.get("reminders.title") == RichText("")


@pytest.mark.parametrize(
    "intervals,enabled",
    [
        ("[3,3,2,1]", "[true,true,true,true]"),
        ('["4",3,2,1]', "[true,true,true,true]"),
        ("[4,3,2,1]", "[1,1,1,1]"),
    ],
)
async def test_unusable_stored_policy_is_an_error_not_an_implicit_default(
    tmp_path, intervals, enabled
):
    database = Database(tmp_path / "policy.sqlite")
    await migrations.migrate(database)
    async with database.transaction() as connection:
        await connection.execute(
            "UPDATE reminder_settings SET intervals_json=?,enabled_json=?", (intervals, enabled)
        )
    settings = ReminderSettings(database)
    with pytest.raises(SettingsUnavailable):
        await settings.read()


async def test_missing_policy_is_unavailable_not_recreated_by_read(tmp_path):
    database = Database(tmp_path / "missing.sqlite")
    await migrations.migrate(database)
    async with database.transaction() as connection:
        await connection.execute("DELETE FROM reminder_settings")
    before = await snapshot(database)
    settings = ReminderSettings(database)
    with pytest.raises(SettingsUnavailable):
        await settings.read()
    assert await snapshot(database) == before
