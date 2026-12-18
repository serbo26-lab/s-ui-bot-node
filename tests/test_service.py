"""Public intake is only available after explicit runtime validation."""

import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from sui_bot.config import load_settings
from sui_bot.prototype import runtime
from sui_bot.service import PrivateLog, ownership, release
from tests.test_payment_evidence import MERCHANT


def configuration(
    tmp_path, monkeypatch, api_url="https://example.test/apiv2", token=None, *, identity=123456789
):
    monkeypatch.setattr("sui_bot.config.CONFIG_DIRECTORY", tmp_path)
    monkeypatch.delenv("SUI_BOT_TEST_BOT_ID", raising=False)
    panel = token or tmp_path / "native"
    for name, value in (
        ("telegram", f"{identity}:" + 36 * "x"),
        ("merchant", MERCHANT),
        ("secret", "fixture"),
    ):
        path = tmp_path / name
        path.write_text(value)
        path.chmod(0o600)
    if token is None:
        panel.write_text("fixture")
    panel.chmod(0o600)
    config = tmp_path / "service.toml"
    content = Path("resources/prototype.ru.json").resolve()
    config.write_text(f'''database="{tmp_path}/customer.sqlite"
content_file="{content}"
[telegram]
expected_bot_id={identity}
token_file="{tmp_path}/telegram"
administrators=[1]
[panel]
api_url="{api_url}"
token_file="{panel}"
[payments.provider]
merchant_id_file="{tmp_path}/merchant"
secret_file="{tmp_path}/secret"
''')
    config.chmod(0o600)
    return config


def test_separate_actor_policy_preserves_role_and_test_gate(tmp_path, monkeypatch):
    config = configuration(tmp_path, monkeypatch)
    original = load_settings(config)
    service = release(original, config).telegram
    assert service.allows_customer(2)
    assert not service.is_administrator(2)
    assert not original.telegram.allows_customer(2)
    assert not service.is_allowed_test_actor(2)
    assert not service.allows_customer(-1)
    assert not service.allows_customer(True)


@pytest.mark.parametrize(
    "change", ["identity", "testers", "secrets", "relative", "panel", "merchant", "public", "side"]
)
async def test_bad_release_inputs_stop_before_bot(tmp_path, monkeypatch, change):
    config = configuration(tmp_path, monkeypatch)
    before = config.read_text()
    if change == "identity":
        monkeypatch.setenv("SUI_BOT_TEST_BOT_ID", "123456789")
    elif change == "testers":
        config.write_text(before.replace("[panel]", "test_users=[2]\n[panel]"))
    elif change == "secrets":
        (tmp_path / "secret").chmod(0o644)
    elif change == "relative":
        config.write_text(before.replace(str(tmp_path) + "/customer.sqlite", "relative.sqlite"))
    elif change == "panel":
        config.write_text(before.split("[panel]")[0])
    elif change == "merchant":
        (tmp_path / "merchant").write_text("wrong")
    elif change == "public":
        config.write_text(before + '[payments.http]\nbind_host="192.0.2.1"\n')
    else:
        (tmp_path / "customer.sqlite").symlink_to(tmp_path / "native")
    bot = AsyncMock()
    monkeypatch.setattr(runtime, "Bot", bot)
    with pytest.raises(ValueError):
        await runtime.serve(config)
    bot.assert_not_called()


def test_exclusion_by_either_identity_or_database(tmp_path):
    with ownership(tmp_path / "one", 1):
        with pytest.raises(RuntimeError), ownership(tmp_path / "two", 1):
            pytest.fail()
        with pytest.raises(RuntimeError), ownership(tmp_path / "one", 2):
            pytest.fail()
    with ownership(tmp_path / "two", 1):
        pass


def test_private_log_strips_user_and_exception_details():
    event = logging.LogRecord("hidden", logging.ERROR, "file", 1, "private %s", ("detail",), None)
    assert PrivateLog().format(event) == "ERROR dependency event"
    event.name = "sui_bot.orders.access.apply"
    event.service_code = "access_evidence"
    assert PrivateLog().format(event) == "ERROR sui_bot.orders.access.apply access_evidence"
