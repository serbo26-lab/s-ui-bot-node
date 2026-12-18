"""Additive bot migration preserves old sources and leaves historical issuance time unknown."""

from zoneinfo import ZoneInfo

from sui_bot.monitoring.models import Period
from sui_bot.monitoring.repository import Monitoring
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials.reading import TrialReads
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def test_47_to_48_preserves_old_grant_and_checksums_without_fabricating_confirmation_date(
    issuance, tmp_path, monkeypatch
):
    source = await issuance.service.issue(100)
    database = Database(tmp_path / "prior.sqlite")
    latest = migrations.MIGRATIONS
    current = latest[:48]
    monkeypatch.setattr(migrations, "MIGRATIONS", current[:47])
    await migrations.migrate(database)
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Example"), NOW
    )
    async with database.transaction() as connection:
        await connection.execute(
            "INSERT INTO trial_grants(id,telegram_id,panel_key,phase,target_json,source_json,"
            "client_id,created_at,sequence) VALUES(?,100,'primary','issued',?,?,?,?,1)",
            (
                source.id,
                source.target.model_dump_json(by_alias=True),
                source.source,
                source.client_id,
                to_timestamp(NOW),
            ),
        )
        async with connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor:
            before = [tuple(row) for row in await cursor.fetchall()]
    monkeypatch.setattr(migrations, "MIGRATIONS", current)
    await migrations.migrate(database)
    async with database.connect() as connection:
        async with connection.execute(
            "SELECT * FROM trial_grants WHERE id=?", (source.id,)
        ) as cursor:
            row = await cursor.fetchone()
        assert row["issued_at"] is None
        assert row["client_id"] == source.client_id
        assert row["target_json"] == source.target.model_dump_json(by_alias=True)
        async with connection.execute(
            "SELECT version,checksum FROM schema_migrations ORDER BY version"
        ) as cursor:
            after = [tuple(row) for row in await cursor.fetchall()]
    assert after[:47] == before
    assert after[-1][0] == 48
    monkeypatch.setattr(migrations, "MIGRATIONS", latest)
    await migrations.migrate(database)
    monitor = Monitoring(database, (999,))
    assert (
        await monitor.read(Period.TODAY, now=NOW, timezone=ZoneInfo("UTC"))
    ).trials_issued.value is None
    all_time = await monitor.read(Period.ALL, now=NOW, timezone=ZoneInfo("UTC"))
    assert all_time.trials_issued.value == 1
    assert all_time.trials_issued.partial

    # The migration keeps the issued fact but cannot recover the old native creation time.
    trials = TrialReads(database, issuance.panel, "primary")
    (grant,) = await trials.current_grants()
    assert grant.native_created_at is None
    assert await trials.list(100) == ()
    assert await trials.active_ids(now=NOW) == ()
