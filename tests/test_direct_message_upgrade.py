"""Append-only bot migration preserves all prior schema definitions, rows and receipts."""

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database


async def snapshot(database):
    async with database.connect() as connection:
        async with connection.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        ) as cursor:
            tables = list(await cursor.fetchall())
        result = {}
        for name, definition in tables:
            async with connection.execute('SELECT * FROM "' + name + '" ORDER BY rowid') as cursor:
                result[name] = (definition, [tuple(row) for row in await cursor.fetchall()])
        return result


async def test_schema36_upgrade_preserves_existing_tables_copy_and_migration_checksums(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "existing-bot.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:36])
        await migrations.migrate(database)
    copy = ContentRepository(database)
    value = RichText("Existing formatted text", (Entity("italic", 0, 8),))
    await copy.seed({"welcome": value, "direct_message.title": RichText("")})
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:37])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 37
    assert set(after) - set(before) == {"direct_message_forms"}
    assert after["direct_message_forms"][1] == []
    await copy.seed(
        {"welcome": RichText("Do not overwrite"), "direct_message.title": RichText("New")}
    )
    assert await copy.get("welcome") == value
    assert await copy.get("direct_message.title") == RichText("")
