"""Append policy forms without rewriting the applied schedule or prior bot records."""

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_direct_message_upgrade import snapshot


async def test_schema42_upgrade_preserves_every_previous_row_checksum_and_edited_schedule(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "prior.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:42])
        await migrations.migrate(database)
    content = ContentRepository(database)
    await content.seed(
        {
            "reminders.policy.title": RichText(""),
            "welcome": RichText("Edited", (Entity("bold", 0, 6),)),
        }
    )
    async with database.transaction() as connection:
        await connection.execute(
            "UPDATE reminder_settings SET paid_enabled=0,revision=9,"
            "intervals_json='[120,90,60,30]',enabled_json='[false,true,false,true]'"
        )
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:43])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"reminder_policy_forms"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 43
    await content.seed({"reminders.policy.title": RichText("Default")})
    assert await content.get("reminders.policy.title") == RichText("")
