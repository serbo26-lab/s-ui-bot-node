"""Issuance observations use completion dates, never reservation dates or repeated readbacks."""

from datetime import timedelta
from zoneinfo import ZoneInfo

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.monitoring.models import Period
from sui_bot.monitoring.repository import Monitoring
from sui_bot.storage.timestamps import to_timestamp
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


async def test_native_confirmation_date_is_written_with_issued_phase_and_reconcile_does_not_move_it(
    issuance,
):
    async def later():
        issuance.clock.now = NOW + timedelta(days=1)

    issuance.panel.after_write = later
    grant = await issuance.service.issue(100)
    async with (
        issuance.database.connect() as connection,
        connection.execute(
            "SELECT created_at,issued_at FROM trial_grants WHERE id=?", (grant.id,)
        ) as cursor,
    ):
        row = await cursor.fetchone()
    assert row["created_at"] == to_timestamp(NOW)
    assert row["issued_at"] == to_timestamp(NOW + timedelta(days=1))
    reports = Monitoring(issuance.database, (999,))
    original = await reports.read(Period.TODAY, now=NOW, timezone=ZoneInfo("UTC"))
    confirmed = await reports.read(Period.TODAY, now=issuance.clock.now, timezone=ZoneInfo("UTC"))
    assert original.trials_issued.value == 0
    assert confirmed.trials_issued.value == 1
    issuance.clock.now += timedelta(days=1)
    await issuance.service.reconcile(100)
    after = await reports.read(Period.TODAY, now=issuance.clock.now, timezone=ZoneInfo("UTC"))
    assert after.trials_issued.value == 0
    assert len(issuance.panel.writes) == 1


async def test_uncertain_native_result_is_partial_and_only_later_confirmation_gets_a_date(issuance):
    async def unavailable():
        issuance.panel.failure = PanelError("transport_error")

    issuance.panel.after_write = unavailable
    grant = await issuance.service.issue(100)
    monitor = Monitoring(issuance.database, (999,))
    partial = await monitor.read(Period.TODAY, now=NOW, timezone=ZoneInfo("UTC"))
    assert partial.trials_issued.value == 0
    assert partial.trials_issued.partial
    async with (
        issuance.database.connect() as connection,
        connection.execute("SELECT issued_at FROM trial_grants WHERE id=?", (grant.id,)) as cursor,
    ):
        assert (await cursor.fetchone())[0] is None
    issuance.panel.failure = None
    issuance.clock.now = NOW + timedelta(days=1)
    await issuance.service.reconcile(100)
    result = await monitor.read(Period.TODAY, now=issuance.clock.now, timezone=ZoneInfo("UTC"))
    assert result.trials_issued.value == 1
    assert not result.trials_issued.partial
    assert len(issuance.panel.writes) == 1
