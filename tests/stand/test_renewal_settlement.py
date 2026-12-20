"""Late receipts and a real periodic reset on the loopback HTTPS panel fixture."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.creation import NewClient
from sui_bot.orders.access.review import AccessReviews, Choice
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import OrderKind
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.stand.test_native_runtime import local_panel as local_panel
from tests.test_access_lifecycle import DAY
from tests.test_late_renewals import apply, invoice
from tests.test_settlement import reconcile, state
from tests.trial_fixtures import offer


@pytest.fixture
async def billing(local_panel, tmp_path):
    settings, trust, _ = local_panel
    database = Database(tmp_path / "billing.sqlite")
    await migrate(database)
    await offer(database, "example")
    now = datetime.now(UTC)
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=100, first_name="Synthetic", username=None), now
    )
    async with database.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example'")
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        service = AccessReviews(database, panel, settings.key, lambda actor: actor == 100)
        choice = Choice(kind=OrderKind.RENEW, client_id=1, offer="example", period="period")
        ctx = SimpleNamespace(database=database, panel=panel, clock=SimpleNamespace(now=now))
        yield ctx, service, choice


async def arrange(ctx, *, cycle, enabled=False):
    now = int(ctx.clock.now.timestamp())
    panel = ctx.panel
    client = await panel.client(1)
    edit = preserve(client, client.group).model_copy(
        update={
            "desc": "TGID=100 PLAN=example",
            "enable": enabled,
            "expiry": now + 5 * DAY,
            "volume": 1000,
            "auto_reset": cycle,
            "reset_days": 30 if cycle else 0,
            "next_reset": now + 5 if cycle else 0,
        }
    )
    await panel.edit_access(edit)
    return await panel.linked_client(1)


async def test_two_independent_native_renewals_after_cancellation(billing):
    ctx, service, choice = billing
    async with ctx.database.transaction() as conn:
        await conn.execute("UPDATE catalog_periods SET reset_days=NULL,auto_reset=0")
    previous = await arrange(
        ctx, cycle=False, enabled=not ctx.panel.settings.conditional_client_writes
    )
    first = await invoice(ctx, service, choice)
    await reconcile(ctx, first, "CANCELED")
    ctx.clock.now += timedelta(seconds=30)
    second = await invoice(ctx, service, choice)
    await reconcile(ctx, second)
    ctx.clock.now += timedelta(hours=1)
    await reconcile(ctx, first)
    for result in (second, first, second, first):
        assert (await apply(ctx, result)).phase == "applied"
        assert not (await state(ctx, result)).held
    after = await ctx.panel.linked_client(1)
    assert (after.expiry, after.volume) == (previous.expiry + 60 * DAY, 3000)
    assert after.enable
    assert after.links == previous.links
    assert after.name == previous.name
    assert (after.up, after.down, after.total_up, after.total_down) == (1, 2, 3, 4)


async def test_native_reset_between_checkout_and_renewal(billing):
    ctx, service, choice = billing
    previous = await arrange(ctx, cycle=True)
    if not ctx.panel.settings.conditional_client_writes:
        # The legacy API cannot detect a second explicit disable before a paid resume.
        with pytest.raises(ApplicationUnavailable):
            await invoice(ctx, service, choice)
        previous = await arrange(ctx, cycle=True, enabled=True)
    assert previous.next_reset > int(datetime.now(UTC).timestamp())
    selected = await invoice(ctx, service, choice)
    # Normal expiry triggers the same panel job as the minute maintenance
    # pass. Use a short-lived second synthetic card to make that pass prompt.
    await ctx.panel.create_client(
        NewClient(
            name="sub_" + uuid4().hex,
            desc="Synthetic timer",
            group=previous.group,
            volume=0,
            expiry=previous.next_reset + 1,
            autoReset=False,
            resetDays=0,
            nextReset=0,
        )
    )
    async with asyncio.timeout(80):
        while (fresh := await ctx.panel.client(1)).next_reset == previous.next_reset:
            await asyncio.sleep(0.25)
    assert fresh.enable is not ctx.panel.settings.conditional_client_writes
    assert (fresh.up, fresh.down, fresh.total_up, fresh.total_down) == (0, 0, 4, 6)
    ctx.clock.now = datetime.now(UTC)
    await reconcile(ctx, selected)
    if ctx.panel.settings.conditional_client_writes:
        for _ in range(2):
            assert (await apply(ctx, selected)).phase == "applied"
        assert not (await state(ctx, selected)).held
        expected = previous.expiry + 30 * DAY
    else:
        # Legacy editbulk cannot distinguish preservation from reset at 0/0.
        with pytest.raises(ApplicationUnavailable):
            await apply(ctx, selected)
        saved = await state(ctx, selected)
        assert not saved.application
        assert saved.receipt
        assert saved.held
        expected = previous.expiry
    after = await ctx.panel.linked_client(1)
    assert after.enable
    assert after.expiry == expected
    assert after.next_reset == fresh.next_reset
    assert after.links == previous.links
    assert after.name == previous.name
    assert (after.up, after.down, after.total_up, after.total_down) == (0, 0, 4, 6)
