"""Optional payment settings read no keys and preserve the original database wait."""

import pytest
from pydantic import ValidationError

from sui_bot.config import Settings, TelegramSettings
from sui_bot.integrations.platega.settings import Credentials
from sui_bot.payments.runtime.lifecycle import payment_runtime
from sui_bot.payments.runtime.settings import (
    CallbackHTTPSettings,
    PaymentRuntimeSettings,
    ReconciliationWorkerSettings,
)
from sui_bot.storage.database import Database
from tests.test_platega_client import MERCHANT
from tests.test_platega_client import settings as settings


def test_default_config_disables_payment_runtime_without_opening_a_key_file(tmp_path):
    config = Settings(
        telegram=TelegramSettings(
            token_file=tmp_path / "absent", expected_bot_id=100, administrators=(200,)
        ),
        database=tmp_path / "db.sqlite",
        content_file=tmp_path / "content.json",
    )
    assert config.payments is None
    assert list(tmp_path.iterdir()) == []


async def test_disabled_context_never_constructs_resources_or_touches_database(
    tmp_path, monkeypatch
):
    def unexpected(*args, **kwargs):
        pytest.fail("Disabled payment runtime constructed resources")

    monkeypatch.setattr("sui_bot.payments.runtime.lifecycle.PaymentRuntime", unexpected)
    async with payment_runtime(None, Database(tmp_path / "absent.sqlite")) as runtime:
        assert runtime is None
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"port": 0},
        {"port": 65536},
        {"port": True},
        {"bind_host": "bad-host"},
        {"bind_host": False},
        {"bind_host": 0},
        {"path": "https://example.test/hook"},
        {"path": "/{dynamic}"},
        {"path": "/hook?x=1"},
        {"request_timeout_seconds": 0},
        {"request_timeout_seconds": 30},
        {"request_timeout_seconds": float("inf")},
        {"busy_timeout_ms": 5001},
        {"request_timeout_seconds": 1, "busy_timeout_ms": 1000},
        {"max_inflight": 0},
        {"max_inflight": True},
    ],
)
def test_http_limits_are_validated_without_starting_a_server(changes):
    with pytest.raises(ValidationError):
        CallbackHTTPSettings(**changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"batch_size": 1},
        {"batch_size": True},
        {"batch_size": 33},
        {"interval_seconds": 0},
        {"interval_seconds": True},
        {"interval_seconds": float("nan")},
        {"wake_limit": 0},
        {"wake_limit": 4097},
    ],
)
def test_worker_limits_prevent_unbounded_background_work(changes):
    with pytest.raises(ValidationError):
        ReconciliationWorkerSettings(**changes)


@pytest.mark.parametrize("secret", ["", "contains space", "nonascii-☃", "x" * 1025])
def test_reused_credentials_validate_injected_snapshots_as_well_as_files(secret):
    with pytest.raises(ValidationError):
        Credentials(merchant_id=MERCHANT, secret=secret)


@pytest.mark.parametrize("timeout", [0, -1, True, 30001])
def test_database_wait_budget_cannot_be_an_invalid_sql_value(tmp_path, timeout):
    with pytest.raises(ValueError):
        Database(tmp_path / "unused.sqlite", busy_timeout_ms=timeout)
    assert list(tmp_path.iterdir()) == []


async def test_short_callback_wait_does_not_change_default_wait(tmp_path):
    regular, intake = (
        Database(tmp_path / "db.sqlite"),
        Database(tmp_path / "db.sqlite", busy_timeout_ms=50),
    )
    async with (
        regular.connect() as connection,
        connection.execute("PRAGMA busy_timeout") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 30000
    async with (
        intake.connect() as connection,
        connection.execute("PRAGMA busy_timeout") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 50


def test_present_settings_do_not_read_credentials_during_validation(settings, monkeypatch):
    def unexpected(*args):
        pytest.fail("Settings validation read provider credentials")

    monkeypatch.setattr(type(settings), "credentials", unexpected)
    value = PaymentRuntimeSettings(provider=settings)
    assert value.http is None
    assert value.worker.batch_size == 8
