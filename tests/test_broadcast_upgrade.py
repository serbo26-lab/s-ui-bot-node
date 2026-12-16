"""The historical 45-to-46 broadcast migration preserves all prior bot data."""

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.test_customer_availability import known_customer
from tests.test_direct_message_upgrade import snapshot


async def test_schema45_upgrade_preserves_every_previous_table_and_checksum(tmp_path, monkeypatch):
    database = Database(tmp_path / "prior.sqlite")
    with monkeypatch.context() as prior:
        prior.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:45])
        await migrations.migrate(database)
    await known_customer(database)
    await ContentRepository(database).seed({"broadcast.title": RichText("")})
    before = await snapshot(database)
    with monkeypatch.context() as candidate:
        candidate.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:46])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"broadcast_forms", "broadcast_recipients"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 46
