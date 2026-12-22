"""Optional scoped reads are configured without I/O and closed with the prototype."""

from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from sui_bot.cli import initialize
from sui_bot.config import DEFAULT_TIMEZONE, load_settings
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.information.contacts import PublicContacts
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from sui_bot.prototype.runtime import run_prototype
from tests.test_config_cli import write_config


def add_panel(path):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(
            '\n[panel]\napi_url="https://panel.example.test/apiv2/"\n'
            'key="primary"\ntoken_file="absent-integration-credential"\n'
        )


async def test_loading_and_initializing_config_does_not_open_panel_credentials_or_network(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("sui_bot.config.CONFIG_DIRECTORY", tmp_path)
    path = write_config(tmp_path)
    (tmp_path / "content.json").write_text("{}")
    add_panel(path)
    with (
        patch.object(
            NativePanelSettings, "token", side_effect=AssertionError("Unexpected credential read")
        ),
        patch("httpx.AsyncClient", side_effect=AssertionError("Unexpected HTTP client")),
    ):
        settings = load_settings(path)
        assert settings.panel.key == "primary"
        await initialize(path)
    assert (tmp_path / "data.sqlite").is_file()


@pytest.mark.parametrize("identity", ["invalid identity", "group/path", "", "x" * 129])
def test_invalid_local_panel_key_is_rejected_before_startup(tmp_path, identity):
    values = {
        "api_url": "https://panel.example.test/apiv2/",
        "key": identity,
        "token_file": tmp_path / "unused",
    }
    with pytest.raises(ValidationError):
        NativePanelSettings.model_validate(values)


def test_rejected_integration_root_and_identity_are_not_silently_reinterpreted(tmp_path):
    with pytest.raises(ValidationError):
        NativePanelSettings.model_validate(
            {
                "api_url": "https://panel.example.test/apiv2/bot/v1/",
                "expected_panel_id": "old-panel",
                "token_file": tmp_path / "unused",
            }
        )


class ObservedTransport(httpx.AsyncBaseTransport):
    def __init__(self):
        self.closed, self.calls = False, 0

    async def handle_async_request(self, request):
        self.calls += 1
        raise AssertionError("Starting polling must not issue panel requests")

    async def aclose(self):
        self.closed = True


@pytest.mark.parametrize("polling_error", [False, True])
async def test_panel_resource_lifetime_is_owned_by_runtime(tmp_path, monkeypatch, polling_error):
    token_file = tmp_path / "integration-token"
    token_file.write_text("synthetic-integration-token")
    panel_settings = NativePanelSettings(
        api_url="https://panel.example.test/apiv2/",
        key="primary",
        token_file=token_file,
    )
    settings = SimpleNamespace(
        telegram=SimpleNamespace(
            expected_bot_id=123456789,
            token=lambda: SecretStr("fixture"),
        ),
        database=tmp_path / "unused.sqlite",
        timezone=DEFAULT_TIMEZONE,
        panel=panel_settings,
        payments=None,
        public_contacts=PublicContacts(),
        source_trust=SourceTrust(),
    )
    bot, dispatcher = AsyncMock(), MagicMock()
    bot.me.return_value = SimpleNamespace(id=123456789)
    bot.get_webhook_info.return_value = SimpleNamespace(url="")
    manager = MagicMock()
    manager.__aenter__, manager.__aexit__ = (
        AsyncMock(return_value=bot),
        AsyncMock(return_value=False),
    )
    dispatcher.start_polling = AsyncMock(
        side_effect=RuntimeError("Synthetic polling failure") if polling_error else None
    )
    transport = ObservedTransport()
    panel = NativePanelClient(panel_settings, transport=transport)
    compose = MagicMock(return_value=dispatcher)
    config_path = Path("fixture.toml")
    monkeypatch.setenv("SUI_BOT_TEST_BOT_ID", "123456789")

    @contextmanager
    def ownership(database, identity):
        assert database == settings.database
        assert identity == settings.telegram.expected_bot_id
        assert not transport.closed
        try:
            yield
        finally:
            assert transport.closed

    with (
        patch("sui_bot.prototype.runtime.load_settings", return_value=settings),
        patch("sui_bot.prototype.runtime.initialize", AsyncMock()),
        patch("sui_bot.prototype.runtime.ownership", ownership),
        patch("sui_bot.prototype.runtime.Bot", return_value=manager),
        patch("sui_bot.prototype.runtime.NativePanelClient", return_value=panel),
        patch("sui_bot.prototype.runtime.compose", compose),
    ):
        if polling_error:
            with pytest.raises(RuntimeError, match="Synthetic polling failure"):
                await run_prototype(config_path)
        else:
            await run_prototype(config_path)
    assert compose.call_args.kwargs["panel"] is panel
    assert transport.closed
    assert transport.calls == 0
