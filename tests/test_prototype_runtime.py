"""A prototype cannot start on another bot or displace an existing webhook."""

import runpy
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import SecretStr

from sui_bot.prototype.runtime import TEST_BOT_ID, run_prototype


@pytest.mark.parametrize("case", ["ok", "wrong_config", "wrong_identity", "webhook"])
async def test_runtime_checks_identity_before_polling(case: str) -> None:
    settings = SimpleNamespace(
        telegram=SimpleNamespace(
            expected_bot_id=TEST_BOT_ID if case != "wrong_config" else 123,
            token=lambda: SecretStr("fixture"),
            is_administrator=lambda identifier: identifier == 1317627872,
        ),
        database=Path("unused.sqlite"),
    )
    bot = AsyncMock()
    bot.get_me.return_value = SimpleNamespace(id=TEST_BOT_ID if case != "wrong_identity" else 123)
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
        for name, value in {
            "load_settings": lambda path: settings,
            "initialize": initialized,
            "Bot": lambda token: manager,
            "Dispatcher": lambda: dispatcher,
            "router": lambda *args: object(),
        }.items():
            stack.enter_context(patch("sui_bot.prototype.runtime." + name, value))
        if case == "ok":
            await run_prototype(Path("fixture.toml"))
            dispatcher.start_polling.assert_awaited_once()
        else:
            with pytest.raises((ValueError, RuntimeError)):
                await run_prototype(Path("fixture.toml"))
            dispatcher.start_polling.assert_not_awaited()
        if case == "wrong_config":
            initialized.assert_not_awaited()


def test_prototype_entry_point() -> None:
    run = AsyncMock()
    with (
        patch("sys.argv", ["prototype", "--config", "fixture.toml"]),
        patch("sui_bot.prototype.runtime.run_prototype", run),
    ):
        runpy.run_module("sui_bot.prototype", run_name="__main__")
    run.assert_awaited_once_with(Path("fixture.toml"))
