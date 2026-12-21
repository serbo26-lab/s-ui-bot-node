"""Invented first-issuance fixture; no installed-panel conformance is implied."""

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.integrations.panel.native.subscriptions import SubscriptionContext
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.native_panel_fixtures import detail
from tests.support.catalog_ledger import CatalogDrafts

NOW = datetime(2026, 1, 1, tzinfo=UTC)


class Panel:
    def __init__(self):
        self.cards, self.writes, self.failure, self.after_write = [], [], None, None
        self.group = NativeGroupFacts(
            name="Synthetic group", node_ids=(1,), ip_limit={"mode": "unlimited", "limit": None}
        )
        self.settings = SimpleNamespace(key="primary")
        self.ip_observation: ClientIP | None = None

    async def subscription_context(self):
        return SubscriptionContext("https://subscriptions.example.test/sub/")

    async def clients(self):
        if self.failure:
            raise self.failure
        return tuple(NativeClientSummary.model_validate(value) for value in self.cards)

    async def client(self, identifier):
        if self.failure:
            raise self.failure
        return NativeClient.model_validate(
            next(value for value in self.cards if value["id"] == identifier)
        )

    async def group_facts(self, name):
        if self.failure:
            raise self.failure
        return self.group

    async def client_ip(self, identifier):
        assert any(client["id"] == identifier for client in self.cards)
        return self.ip_observation

    async def create_client(self, value):
        self.writes.append(value)
        self.cards.append(detail(id=19 + len(self.writes), **value.wire()))
        if self.after_write:
            await self.after_write()


async def offer(database, key, *, price=10000, days=30, position=0):
    drafts = CatalogDrafts(database)
    await drafts.create(key, OfferMetadata(title="Synthetic " + key), now=NOW)
    await drafts.add_period(
        key,
        "period",
        PeriodTerms(days=days, price_minor=price, quota_bytes=1000, auto_reset=True, reset_days=30),
        expected_revision=1,
        now=NOW,
    )
    async with database.transaction() as connection:
        await connection.execute(
            "UPDATE catalog_offers SET state='published',position=? WHERE key=?", (position, key)
        )
        await connection.execute(
            "INSERT INTO catalog_native_group_bindings VALUES(?, 'primary','Synthetic group',?,0)",
            (key, "a" * 64),
        )


@pytest.fixture
async def issuance(tmp_path):
    database = Database(tmp_path / "trial.sqlite")
    await migrate(database)
    await offer(database, "example")
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=100, username=None, first_name="Invented user"), NOW
    )
    panel, clock = Panel(), SimpleNamespace(now=NOW, allowed=True)
    service = TrialIssuance(
        database,
        panel,
        "primary",
        lambda actor: actor == 100 and clock.allowed,
        clock=lambda: clock.now,
    )
    return SimpleNamespace(database=database, panel=panel, service=service, clock=clock)
