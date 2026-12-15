"""Contextual input reads only the currently bound owner/message and role."""

from datetime import timedelta

import pytest

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from tests.test_navigation import NOW, bound
from tests.test_navigation import store as store


async def test_current_follows_the_latest_binding_and_survives_repository_restart(store):
    first = await bound(store)
    assert (await store.current(1, 10, now=NOW)).token == first.token
    second = await bound(store)
    assert (await type(store)(store.database).current(1, 10, now=NOW)).token == second.token


@pytest.mark.parametrize("case", ["owner", "message", "role", "closed", "expired"])
async def test_current_rejects_foreign_missing_closed_expired_or_unauthorized_context(store, case):
    view = await bound(store, admin=case == "role")
    if case == "closed":
        await store.close(callback_data(view.token, "close"), 1, 1, 10, now=NOW)
    actor = 2 if case == "owner" else 1
    message = 11 if case == "message" else 10
    observed = NOW + timedelta(days=8) if case == "expired" else NOW
    with pytest.raises(NavigationUnavailable):
        await store.current(actor, message, now=observed)
