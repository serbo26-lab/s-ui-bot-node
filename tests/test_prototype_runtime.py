"""A prototype cannot start on another bot or displace an existing webhook."""

import runpy
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from sui_bot.config import DEFAULT_TIMEZONE
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.information.contacts import PublicContacts
from sui_bot.prototype.runtime import run_prototype

TEST_BOT_ID = 123456789


@pytest.mark.parametrize(
    "case", ["ok", "wrong_config", "wrong_identity", "webhook", "missing_guard", "invalid_guard"]
)
async def test_runtime_checks_identity_before_polling(case: str) -> None:
    settings = SimpleNamespace(
        telegram=SimpleNamespace(
            expected_bot_id=TEST_BOT_ID if case != "wrong_config" else 123,
            token=lambda: SecretStr("fixture"),
            is_administrator=lambda identifier: identifier == 42,
        ),
        database=Path("unused.sqlite"),
        timezone=DEFAULT_TIMEZONE,
        panel=None,
        payments=None,
        public_contacts=PublicContacts(),
        source_trust=SourceTrust(),
    )
    bot = AsyncMock()
    bot.me.return_value = SimpleNamespace(id=TEST_BOT_ID if case != "wrong_identity" else 123)
    bot.get_webhook_info.return_value = SimpleNamespace(
        url="https://example.test/" if case == "webhook" else ""
    )
    manager = MagicMock()
    manager.__aenter__ = AsyncMock(return_value=bot)
    manager.__aexit__ = AsyncMock(return_value=False)
    dispatcher = MagicMock()
    dispatcher.start_polling = AsyncMock()
    initialized = AsyncMock()
    with ExitStack() as stack:
        guard = {"missing_guard": "", "invalid_guard": "invalid"}.get(case, str(TEST_BOT_ID))
        stack.enter_context(patch.dict("os.environ", {"SUI_BOT_TEST_BOT_ID": guard}))
        for name, value in {
            "load_settings": lambda path: settings,
            "initialize": initialized,
            "Bot": lambda token: manager,
            "compose": lambda *args, **kwargs: dispatcher,
        }.items():
            stack.enter_context(patch("sui_bot.prototype.runtime." + name, value))
        if case == "ok":
            await run_prototype(Path("fixture.toml"))
            dispatcher.start_polling.assert_awaited_once()
            options = dispatcher.start_polling.call_args.kwargs
            assert options["handle_as_tasks"] is True
            assert options["tasks_concurrency_limit"] == 16
        else:
            with pytest.raises((ValueError, RuntimeError)):
                await run_prototype(Path("fixture.toml"))
            dispatcher.start_polling.assert_not_awaited()
        if case in {"wrong_config", "missing_guard", "invalid_guard"}:
            initialized.assert_not_awaited()


def test_prototype_entry_point() -> None:
    run = AsyncMock()
    with (
        patch("sys.argv", ["prototype", "--config", "fixture.toml"]),
        patch("sui_bot.prototype.runtime.run_prototype", run),
    ):
        runpy.run_module("sui_bot.prototype", run_name="__main__")
    run.assert_awaited_once_with(Path("fixture.toml"))


async def test_absent_private_identity_fails_before_initialization(monkeypatch):
    monkeypatch.delenv("SUI_BOT_TEST_BOT_ID", raising=False)
    initialized = AsyncMock()
    with (
        patch("sui_bot.prototype.runtime.load_settings", return_value=SimpleNamespace()),
        patch("sui_bot.prototype.runtime.initialize", initialized),
        pytest.raises(ValueError, match="private test-bot identity"),
    ):
        await run_prototype(Path("fixture.toml"))
    initialized.assert_not_awaited()
