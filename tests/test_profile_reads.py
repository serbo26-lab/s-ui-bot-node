"""Profiles read the actual customer registry and support without creating identities."""

from dataclasses import replace

import aiosqlite
import pytest

from sui_bot.profiles.repository import ProfileRepository
from sui_bot.support.models import Actor
from sui_bot.users.repository import CustomerRepository
from tests.test_customers import identity
from tests.test_support_browser import NOW
from tests.test_support_browser import browser as browser


async def test_historical_ticket_owner_is_not_registered_by_profile_read(browser):
    app, _, _ = browser
    registry = CustomerRepository(app.database)
    profile = await ProfileRepository(app.database).read(100)
    assert profile.telegram_id == 100
    assert profile.customer is None
    assert profile.tickets == 1
    assert profile.open_tickets == 1
    assert await registry.get(100) is None
    assert (await registry.directory()).total == 0


async def test_current_identity_and_unknown_registration_date_are_preserved(browser):
    app, support, receipt = browser
    registry = CustomerRepository(app.database)
    initial = await registry.observe(identity(username="Current_Name"), NOW)
    async with app.database.transaction() as connection:
        await connection.execute("UPDATE customers SET first_seen_at=NULL WHERE telegram_id=100")
    ticket = await support.get(Actor(1, True), receipt.ticket_id)
    await support.close(Actor(1, True), ticket.id, expected_revision=ticket.revision, now=NOW)
    profile = await ProfileRepository(app.database).read(100)
    assert profile.customer.reference == initial.reference
    assert profile.customer.username == "Current_Name"
    assert profile.customer.first_seen_at is None
    assert profile.tickets == 1
    assert profile.open_tickets == 0


async def test_missing_customer_with_no_tickets_has_only_actual_support_zeroes(browser):
    app, _, _ = browser
    profile = await ProfileRepository(app.database).read(777)
    assert profile.customer is None
    assert profile.tickets == 0
    assert profile.open_tickets == 0
    assert profile.telegram_id == 777
    # The timestamp itself can contain the ID digits in its microseconds.
    assert "777" not in repr(replace(profile, observed_at=NOW))
    collision = replace(profile, observed_at=NOW.replace(microsecond=747779))
    assert repr(collision) == repr(replace(collision, telegram_id=778))
    assert (await CustomerRepository(app.database).directory()).total == 0


@pytest.mark.parametrize("identifier", [0, -1, True, 2**63])
async def test_profile_requires_a_positive_unambiguous_identifier(browser, identifier):
    app, _, _ = browser
    profiles = ProfileRepository(app.database)
    with pytest.raises(ValueError):
        await profiles.read(identifier)


async def test_storage_failure_is_not_reported_as_empty_customer_or_zero_tickets(browser):
    app, _, _ = browser
    async with app.database.transaction() as connection:
        await connection.execute("ALTER TABLE support_tickets RENAME TO inaccessible_tickets")
    profiles = ProfileRepository(app.database)
    with pytest.raises(aiosqlite.OperationalError):
        await profiles.read(100)
