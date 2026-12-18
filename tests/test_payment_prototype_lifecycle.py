"""The test-bot identity guard precedes payment startup and polling exit closes it."""

from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import pytest
from pydantic import SecretStr

from sui_bot.config import DEFAULT_TIMEZONE
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.information.contacts import PublicContacts
from sui_bot.prototype.runtime import run_prototype


@pytest.mark.parametrize("mode", ["ok", "polling_error", "wrong_identity", "webhook"])
async def test_payment_context_obeys_identity_guard_and_polling_lifecycle(mode, monkeypatch):
    events = []
    settings = SimpleNamespace(
        telegram=SimpleNamespace(expected_bot_id=100, token=lambda: SecretStr("synthetic")),
        database=Path("unused.sqlite"),
        timezone=DEFAULT_TIMEZONE,
        panel=None,
        public_contacts=PublicContacts(),
        source_trust=SourceTrust(),
        payments=object(),
    )
    bot = AsyncMock()
    bot.me.return_value = SimpleNamespace(id=200 if mode == "wrong_identity" else 100)
    bot.get_webhook_info.return_value = SimpleNamespace(
        url="https://example.test/" if mode == "webhook" else ""
    )
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=bot)
    manager.__aexit__ = AsyncMock(return_value=False)

    @asynccontextmanager
    async def payments(configuration, database):
        assert configuration is settings.payments
        events.append("start")
        try:
            yield None
        finally:
            events.append("stop")

    async def polling(*args, **kwargs):
        assert events == ["start"]
        events.append("polling")
        if mode == "polling_error":
            raise RuntimeError("synthetic polling failure")

    dispatcher = MagicMock()
    dispatcher.start_polling = polling
    monkeypatch.setenv("SUI_BOT_TEST_BOT_ID", "100")
    with (
        patch("sui_bot.prototype.runtime.load_settings", return_value=settings),
        patch("sui_bot.prototype.runtime.initialize", AsyncMock()),
        patch("sui_bot.prototype.runtime.Bot", return_value=manager),
        patch("sui_bot.prototype.runtime.compose", return_value=dispatcher),
        patch("sui_bot.prototype.runtime.payment_runtime", payments),
    ):
        if mode == "ok":
            await run_prototype(Path("fixture.toml"))
        else:
            with pytest.raises(RuntimeError):
                await run_prototype(Path("fixture.toml"))
    assert events == (["start", "polling", "stop"] if mode in {"ok", "polling_error"} else [])


async def test_application_worker_uses_the_open_panel_and_stops_before_it_closes(monkeypatch):
    events = []
    settings = SimpleNamespace(
        telegram=SimpleNamespace(
            expected_bot_id=100,
            allows_customer=lambda _: True,
            token=lambda: SecretStr("synthetic"),
        ),
        database=Path("unused.sqlite"),
        timezone=DEFAULT_TIMEZONE,
        panel=SimpleNamespace(key="test-panel"),
        public_contacts=PublicContacts(),
        source_trust=SourceTrust(),
        payments=object(),
    )
    bot = AsyncMock()
    bot.me.return_value = SimpleNamespace(id=100, username="example_bot")
    bot.get_webhook_info.return_value = SimpleNamespace(url="")
    manager = MagicMock()
    manager.__aenter__, manager.__aexit__ = (
        AsyncMock(return_value=bot),
        AsyncMock(return_value=False),
    )
    panel = SimpleNamespace(settings=settings.panel)

    @asynccontextmanager
    async def panel_context():
        events.append("panel-open")
        yield panel
        events.append("panel-closed")

    @asynccontextmanager
    async def payment_context(*_):
        events.append("payment-open")
        yield SimpleNamespace(
            client=SimpleNamespace(merchant_id=UUID(int=10)),
            worker=SimpleNamespace(wake=MagicMock()),
        )
        events.append("payment-closed")

    async def starting():
        events.append("application-started")

    async def stopping():
        events.append("application-stopped")

    async def polling(*_, **_options):
        events.append("polling")

    worker = SimpleNamespace(start=starting, stop=stopping)
    existing = SimpleNamespace(start=AsyncMock(), stop=AsyncMock())
    dispatcher = MagicMock(start_polling=polling)
    monkeypatch.setenv("SUI_BOT_TEST_BOT_ID", "100")
    with (
        patch("sui_bot.prototype.runtime.load_settings", return_value=settings),
        patch("sui_bot.prototype.runtime.initialize", AsyncMock()),
        patch("sui_bot.prototype.runtime.Bot", return_value=manager),
        patch("sui_bot.prototype.runtime.NativePanelClient", return_value=panel_context()),
        patch("sui_bot.prototype.runtime.compose", return_value=dispatcher) as composition,
        patch("sui_bot.prototype.runtime.payment_runtime", payment_context),
        patch("sui_bot.prototype.runtime.AccessWorker", return_value=existing),
        patch("sui_bot.prototype.runtime.PaidPurchaseWorker", return_value=worker) as built,
    ):
        await run_prototype(Path("fixture.toml"))
    existing.start.assert_awaited_once()
    existing.stop.assert_awaited_once()
    services = composition.call_args.kwargs["checkout"]
    assert services.purchase.reader is panel
    assert services.payments.merchant_id == UUID(int=10)
    application = built.call_args.args[0]
    assert application.panel is panel
    assert application.panel_key == "test-panel"
    assert events == [
        "panel-open",
        "payment-open",
        "application-started",
        "polling",
        "application-stopped",
        "payment-closed",
        "panel-closed",
    ]
