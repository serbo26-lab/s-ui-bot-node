"""Intersect existing identities with observed eligibility without another user registry."""

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository


@pytest.fixture
async def users(tmp_path):
    database = Database(tmp_path / "directory.sqlite")
    await migrate(database)
    repository = CustomerRepository(database)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    for identifier in range(1, 26):
        await repository.observe(
            TelegramIdentity(telegram_id=identifier, username="Shared", first_name="Example"),
            now + timedelta(seconds=identifier // 2),
        )
    return repository


async def test_selected_identity_intersection_retains_count_order_and_complete_keyset_pages(users):
    selected = [identifier for identifier in range(1, 26) if identifier % 2 == 1]
    expected = sorted(selected, key=lambda identifier: (-(identifier // 2), identifier))
    first = await users.directory(telegram_ids=selected, limit=10)
    assert first.total == 13
    assert [customer.telegram_id for customer in first.customers] == expected[:10]
    second = await users.directory(telegram_ids=selected, limit=10, after=first.next_position)
    assert second.total == 13
    assert [customer.telegram_id for customer in second.customers] == expected[10:]
    assert second.next_position is None
    assert (await users.directory()).total == 25


async def test_empty_selection_is_distinct_from_all_known_users_and_unknown_ids_add_no_identity(
    users,
):
    assert (await users.directory(telegram_ids=[])).customers == ()
    assert (await users.directory(telegram_ids=[1000])).total == 0
    assert await users.get(1000) is None
    assert (await users.directory()).total == 25


async def test_exact_case_insensitive_search_intersects_the_same_selection(users):
    assert (await users.directory(query="@sHaReD", telegram_ids=[2, 2, 4])).total == 2
    assert (await users.directory(query="2", telegram_ids=[2])).total == 1
    assert (await users.directory(query="2", telegram_ids=[4])).total == 0
    assert (await users.directory(query="@different", telegram_ids=[2])).total == 0


@pytest.mark.parametrize("identifier", [True, 0, -1, "2", 2**63])
async def test_selection_rejects_nonidentities_instead_of_coercing_them(users, identifier):
    with pytest.raises(ValidationError):
        await users.directory(telegram_ids=[identifier])
    assert (await users.directory()).total == 25


async def test_large_selection_uses_one_bound_parameter_and_never_multiplies_rows(users):
    page = await users.directory(telegram_ids=[*range(1, 2001), *range(1, 26)], limit=100)
    assert page.total == 25
    assert len({customer.telegram_id for customer in page.customers}) == 25
