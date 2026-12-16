"""Append trial history without editing schema38 definitions or losing issued facts."""

from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials import store
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_direct_message_upgrade import snapshot
from tests.trial_fixtures import NOW


async def test_schema38_upgrade_retains_prior_grant_and_all_other_data(tmp_path, monkeypatch):
    database = Database(tmp_path / "schema38.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:38])
        await migrations.migrate(database)
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Invented user"), NOW
    )
    target = NewClient(
        name="sub_" + "a" * 32,
        desc="TGID=100 PLAN=trial TEST",
        group="Synthetic group",
        expiry=int(NOW.timestamp()) + 864000,
        volume=0,
        autoReset=False,
        resetDays=0,
        nextReset=0,
    )
    async with database.transaction() as connection:
        await connection.execute(
            "INSERT INTO trial_grants VALUES(?,100,'primary','issued',?,?,10,?)",
            ("a" * 32, target.model_dump_json(by_alias=True), "{}", to_timestamp(NOW)),
        )
    before = await snapshot(database)
    with monkeypatch.context() as current:
        current.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:39])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    for name in before.keys() - {"schema_migrations", "trial_grants"}:
        assert after[name] == before[name]
    assert set(after) - set(before) == {"trial_endings"}
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 39
    assert after["trial_grants"][1][0][:-1] == before["trial_grants"][1][0]
    assert after["trial_grants"][1][0][-1] == 1
    assert after["trial_endings"][1] == []
    async with database.connect() as connection:
        grant = await store.latest(connection, 100, "primary")
    assert grant.sequence == 1
    assert grant.target == target
