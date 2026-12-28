"""A single page shares reads, never authorization, ownership or write checks."""

from unittest.mock import AsyncMock

import pytest

from sui_bot.trials.issuance import TrialMenuPage
from sui_bot.trials.models import TrialUnavailable
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import issuance as issuance


async def test_page_shares_observations_but_checks_ownership_per_user(issuance):
    panel, service = issuance.panel, issuance.service
    service.allowed = lambda actor: True
    for actor in (101, 102):
        await CustomerRepository(issuance.database).observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Test"),
            issuance.clock.now,
        )
    panel.cards.append(detail(id=9, desc="TGID=101 PLAN=example"))
    panel.clients = AsyncMock(wraps=panel.clients)
    panel.group_facts = AsyncMock(wraps=panel.group_facts)
    page = TrialMenuPage()
    assert await service.available(100, page)
    assert not await service.available(101, page)
    assert await service.available(102, page)
    panel.clients.assert_awaited_once()
    panel.group_facts.assert_awaited_once()
    panel.cards.append(detail(id=10, desc="TGID=100 PLAN=example"))
    with pytest.raises(TrialUnavailable):
        await service.issue(100)
    assert not panel.writes
    assert not await service.available(100, TrialMenuPage())
    assert panel.clients.await_count == 3
