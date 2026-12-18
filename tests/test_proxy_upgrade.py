"""Direct BOT schema 46 to 47 preserves every previous table, row and checksum."""

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.telegram_proxies.repository import ProxyCatalog


async def prior_state(database):
    async with database.connect() as connection:
        await connection.execute("BEGIN")
        async with connection.execute(
            "SELECT name,sql FROM sqlite_master WHERE type='table' ORDER BY name"
        ) as cursor:
            definitions = [tuple(row) for row in await cursor.fetchall()]
        contents = {}
        for name, _ in definitions:
            quoted = '"' + name.replace('"', '""') + '"'
            async with connection.execute("SELECT * FROM " + quoted) as cursor:
                contents[name] = [tuple(row) for row in await cursor.fetchall()]
        return definitions, contents


async def test_direct_upgrade_keeps_previous_data_native_entities_and_disabled_global_flag(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema46.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:46])
        await migrations.migrate(database)
    content = ContentRepository(database)
    description = RichText("Existing proxy instructions", (Entity("italic", 0, 8),))
    await content.seed({"proxy.body": description, "welcome": RichText("")})
    async with database.transaction() as connection:
        await connection.execute("UPDATE feature_flags SET enabled=0 WHERE key='proxy'")
    definitions, contents = await prior_state(database)
    with monkeypatch.context() as candidate:
        candidate.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:47])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after_definitions, after_contents = await prior_state(database)
    after_schema = dict(after_definitions)
    for name, definition in definitions:
        assert after_schema[name] == definition
        if name == "schema_migrations":
            assert after_contents[name][:46] == contents[name]
        else:
            assert after_contents[name] == contents[name]
    assert set(after_schema) - set(dict(definitions)) == {
        "telegram_proxy_settings",
        "telegram_proxies",
        "telegram_proxy_forms",
    }
    assert [row[0] for row in after_contents["schema_migrations"]] == list(range(1, 48))
    assert await content.get("proxy.body") == description
    assert await content.get("welcome") == RichText("")
    assert not (await ProxyCatalog(database).read()).settings.enabled
    assert (await ProxyCatalog(database).read()).entries == ()
