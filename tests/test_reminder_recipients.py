"""Composed reminder jobs require current, reachable bot users in both intake modes."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from sui_bot.migration.business import people
from sui_bot.migration.exchange import Package
from sui_bot.prototype.composition import compose
from sui_bot.reminders.runs import request
from sui_bot.service import CustomerIntake
from sui_bot.telegram.reminders.worker import ReminderWorker
from sui_bot.users.availability import record
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.native_panel_fixtures import detail
from tests.test_migration_rehearsal import package
from tests.test_reminder_admin_ui import app as app


def worker(app, *, public=True, allowed=()):
    settings = app.settings.model_copy(update={"test_users": allowed})
    if public:
        settings = CustomerIntake.model_validate(settings.model_dump())
    dispatcher = compose(app.bot, app.database, settings, panel=app.panel)
    return next(
        task
        for handler in dispatcher.startup.handlers
        if isinstance((task := getattr(handler.callback, "__self__", None)), ReminderWorker)
    )


async def known_customer(database):
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=42, username=None, first_name="Example"),
        datetime.now(UTC) - timedelta(hours=1),
    )


def due(actor):
    return detail(
        id=actor,
        name=f"Example {actor}",
        desc=f"TGID={actor} PLAN=example",
        expiry=int(datetime.now(UTC).timestamp()) + 600,
        enable=False,
    )


def messages(app):
    return [call.chat_id for call in app.session.calls if call.__api_method__.startswith("send")]


@pytest.mark.parametrize("public", [False, True])
async def test_panel_only_marker_cannot_enroll_a_recipient_or_trigger_a_reminder(app, public):
    app.panel.cards = [due(42)]
    await worker(app, public=public, allowed=() if public else (42,)).cycle()
    assert messages(app) == []
    assert await CustomerRepository(app.database).get(42) is None
    async with (
        app.database.connect() as conn,
        conn.execute("SELECT COUNT(*) FROM reminder_generations") as cur,
    ):
        assert (await cur.fetchone())[0] == 0


@pytest.mark.parametrize(
    ("public", "allowed", "expected"), [(True, (), [42]), (False, (42,), [42]), (False, (), [])]
)
async def test_recipient_checks_keep_both_authorization_policies(app, public, allowed, expected):
    await known_customer(app.database)
    app.panel.cards = [due(42)]
    await worker(app, public=public, allowed=allowed).cycle()
    assert messages(app) == expected
    assert not app.panel.writes


async def test_imported_history_includes_unknown_first_seen_and_preserves_blocks(app):
    data = package()
    data["customers"][0]["first_seen"] = None
    async with app.database.transaction() as conn:
        await people(conn, Package.model_validate_json(json.dumps(data)))
    app.panel.cards = [due(101), due(102), due(103)]
    await worker(app).cycle()
    assert messages(app) == [101]


async def test_unreachable_is_rechecked_before_send_and_next_run_can_recover(app):
    await known_customer(app.database)
    app.panel.cards = [due(42)]
    sender = worker(app).cycle.__self__
    advance = sender.advance
    now = datetime.now(UTC)

    async def lost_contact(generation):
        async with app.database.transaction() as conn:
            await record(conn, 42, reachable=False, at=now)
        await advance(generation)

    sender.advance = lost_contact
    await sender.tick()
    assert messages(app) == []
    async with app.database.transaction() as conn:
        await record(conn, 42, reachable=True, at=now + timedelta(seconds=1))
    restarted = worker(app).cycle.__self__
    later = now + timedelta(minutes=6)
    restarted.clock = restarted.renderer.clock = restarted.runner.clock = lambda: later
    await restarted.tick()
    assert messages(app) == [42]


async def test_manual_run_ignores_customer_with_newer_failure_and_owner_outside_registry(app):
    await known_customer(app.database)
    app.panel.cards = [due(42), due(43)]
    now = datetime.now(UTC)
    async with app.database.transaction() as conn:
        await record(conn, 42, reachable=False, at=now)
        await request(conn, "manual", "a" * 24, now, 1)
    await worker(app).cycle()
    assert messages(app) == []
    async with (
        app.database.connect() as conn,
        conn.execute("SELECT phase,rejected FROM reminder_runs WHERE source='manual'") as cur,
    ):
        assert tuple(await cur.fetchone()) == ("complete", 2)
