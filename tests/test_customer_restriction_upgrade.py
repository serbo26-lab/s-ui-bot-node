"""Append bot-only restrictions while preserving all previously applied data/checksums."""

from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_direct_message_upgrade import snapshot
from tests.trial_fixtures import NOW


async def test_schema39_upgrade_preserves_prior_bot_data_and_checksums(tmp_path, monkeypatch):
    database = Database(tmp_path / "schema39.sqlite")
    with monkeypatch.context() as previous:
        previous.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:39])
        await migrations.migrate(database)
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Invented user"), NOW
    )
    before = await snapshot(database)
    with monkeypatch.context() as target:
        target.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:40])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"customer_restrictions", "customer_restriction_forms"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 40
