"""Configuration validation and explicit database initialization."""

import asyncio
import json
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.cli import initialize, main
from sui_bot.config import TelegramSettings, load_settings
from sui_bot.content.repository import ContentRepository
from sui_bot.storage.database import Database


@pytest.fixture(autouse=True)
def config_directory(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("sui_bot.config.CONFIG_DIRECTORY", tmp_path)


def write_config(tmp_path: Path) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(
        'database="' + (tmp_path / "data.sqlite").as_posix() + '"\n'
        'content_file="' + (tmp_path / "content.json").as_posix() + '"\n'
        '[telegram]\ntoken_file="' + (tmp_path / "token").as_posix() + '"\n'
        "expected_bot_id=123456789\nadministrators=[123]\n",
        encoding="utf-8",
    )
    return path


def test_settings_hide_token_and_check_bot_identity(tmp_path: Path) -> None:
    path = write_config(tmp_path)
    token = "123456789:" + "x" * 35
    (tmp_path / "token").write_text(token)
    settings = load_settings(path)
    assert token not in repr(settings)
    assert settings.telegram.token().get_secret_value() == token
    assert settings.telegram.is_administrator(123)
    assert not settings.telegram.is_administrator(124)


@pytest.mark.parametrize("value", ["", "invalid", "987654321:" + "x" * 35, "123456789:short"])
def test_invalid_or_wrong_bot_tokens_are_rejected(tmp_path: Path, value: str) -> None:
    token = tmp_path / "token"
    token.write_text(value)
    settings = TelegramSettings(token_file=token, expected_bot_id=123456789, administrators=(123,))
    with pytest.raises(ValueError):
        settings.token()


def test_unknown_config_keys_are_rejected(tmp_path: Path) -> None:
    path = write_config(tmp_path)
    path.write_text(path.read_text() + "unknown=true\n")
    with pytest.raises(ValidationError):
        load_settings(path)


async def test_initialize_seeds_native_entities_without_network(tmp_path: Path) -> None:
    path = write_config(tmp_path)
    (tmp_path / "content.json").write_text(
        json.dumps(
            {"welcome": {"text": "Hello", "entities": [{"type": "bold", "offset": 0, "length": 5}]}}
        )
    )
    await initialize(path)
    value = await ContentRepository(Database(tmp_path / "data.sqlite")).get("welcome")
    assert value.text == "Hello"
    assert value.entities[0].type == "bold"


def test_cli_initialization_uses_explicit_config(tmp_path: Path) -> None:
    path = write_config(tmp_path)
    (tmp_path / "content.json").write_text("{}")
    with patch("sys.argv", ["sui-bot", "initialize", "--config", str(path)]):
        main()
    assert (tmp_path / "data.sqlite").is_file()


def test_cli_imports_commercial_markers_without_loading_token(tmp_path: Path, capsys) -> None:
    path = write_config(tmp_path)
    (tmp_path / "content.json").write_text("{}")
    with patch("sys.argv", ["sui-bot", "initialize", "--config", str(path)]):
        main()
    source = tmp_path / "commercial.json"
    source.write_text(
        json.dumps(
            {
                "format_version": 1,
                "server_code": "LAB",
                "offers": [{"key": "sample", "title": "Existing commercial name"}],
            }
        )
    )
    with patch(
        "sys.argv",
        ["sui-bot", "import-commercial-markers", "--config", str(path), "--source", str(source)],
    ):
        main()
    assert json.loads(capsys.readouterr().out) == {"created": 1, "existing": 0}
    plans = asyncio.run(CatalogMarkers(Database(tmp_path / "data.sqlite")).read())
    assert {value.marker for value in plans} == {"sample", "sample_LAB"}


@pytest.mark.parametrize(
    "command,extra",
    [
        ("initialize", ["--source", "unused.json"]),
        ("import-commercial-markers", []),
    ],
)
def test_cli_rejects_missing_or_misplaced_source(tmp_path: Path, command, extra) -> None:
    with (
        patch("sys.argv", ["sui-bot", command, "--config", str(write_config(tmp_path)), *extra]),
        pytest.raises(SystemExit) as error,
    ):
        main()
    assert error.value.code == 2


def test_module_entry_point(tmp_path: Path) -> None:
    path = write_config(tmp_path)
    (tmp_path / "content.json").write_text("{}")
    with patch("sys.argv", ["sui_bot", "initialize", "--config", str(path)]):
        runpy.run_module("sui_bot", run_name="__main__")
    assert (tmp_path / "data.sqlite").is_file()


def test_config_path_is_confined_to_trusted_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = write_config(tmp_path)
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    monkeypatch.setattr("sui_bot.config.CONFIG_DIRECTORY", allowed)
    with pytest.raises(ValueError, match="outside"):
        load_settings(path)


def test_non_toml_config_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "secret"
    path.write_text("not a config")
    with pytest.raises(ValueError, match="TOML"):
        load_settings(path)
