"""Both console entry points keep operator data out of stderr and tracebacks."""

import asyncio
import logging
import runpy
import sys
from unittest.mock import patch

import pytest

from sui_bot.cli import main
from sui_bot.prototype import runtime

PRIVATE = "https://example.test/fixture-path?actor=123456789"


def prototype() -> None:
    runpy.run_module("sui_bot.prototype", run_name="__main__")


@pytest.mark.parametrize(
    ("command", "target", "message"),
    [
        ("prototype", "run_prototype", "Prototype stopped."),
        ("serve", "serve", "Service stopped."),
    ],
)
def test_polling_errors_do_not_expose_dependency_payloads(
    command, target, message, monkeypatch, capsys
):
    """Simulate a nested API exception and a background task failure."""
    calls = []

    async def fail(path):
        calls.append(path.name)
        try:
            raise OSError(PRIVATE)
        except OSError as cause:
            logging.getLogger("aiogram").exception("API failed for %s", PRIVATE)
            asyncio.get_running_loop().call_exception_handler(
                {"message": PRIVATE, "exception": cause}
            )
            raise RuntimeError(PRIVATE) from cause

    monkeypatch.setattr(runtime, target, fail)
    arguments = ["sui-bot", command] if command == "serve" else ["prototype"]
    monkeypatch.setattr(sys, "argv", [*arguments, "--config", "example.toml"])
    start = main if command == "serve" else prototype
    with pytest.raises(SystemExit) as error:
        start()
    assert calls == ["example.toml"]
    assert str(error.value).startswith(message)
    assert PRIVATE not in str(error.value)
    assert error.value.__suppress_context__
    result = capsys.readouterr()
    assert result.out == ""
    assert result.err.splitlines() == ["ERROR dependency event"] * 2


@pytest.mark.parametrize(
    ("start", "args"),
    [
        (prototype, ()),
        (main, ("initialize",)),
        (main, ("import-commercial-markers", "--source", "f")),
    ],
)
def test_invalid_configuration_omits_values_and_local_paths(
    start, args, tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr("sui_bot.config.CONFIG_DIRECTORY", tmp_path)
    file = tmp_path / "private-name.toml"
    file.write_text(f'unknown = "{PRIVATE}"')
    monkeypatch.setattr(sys, "argv", ["fixture", *args, "--config", str(file)])
    with pytest.raises(SystemExit) as error:
        start()
    assert str(error.value).startswith(("Prototype stopped.", "Maintenance stopped."))
    assert PRIVATE not in str(error.value)
    assert file.name not in str(error.value)
    output = capsys.readouterr()
    assert output.out == ""
    assert output.err == ""


@pytest.mark.parametrize(
    ("start", "args"),
    [(prototype, ("--config", "fixture", PRIVATE)), (main, (PRIVATE,)), (main, ("--source",))],
)
def test_invalid_arguments_never_echo_unknown_values(start, args, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["fixture", *args])
    with pytest.raises(SystemExit) as error:
        start()
    assert error.value.code == 2
    details = capsys.readouterr().err
    assert "--help" in details
    assert "Traceback" not in details
    assert PRIVATE not in details


@pytest.mark.parametrize("failure", [KeyboardInterrupt, asyncio.CancelledError])
def test_interrupted_maintenance_keeps_errors_private(failure, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["fixture", "initialize", "--config", "example.toml"])
    with (
        patch("sui_bot.cli.initialize", side_effect=failure(PRIVATE)),
        pytest.raises(SystemExit) as error,
    ):
        main()
    assert PRIVATE not in str(error.value)
    assert capsys.readouterr().err == ""
