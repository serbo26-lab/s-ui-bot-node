"""Native expiry and traffic presentation use exact panel seconds and counter semantics."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.quantities import GIB
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.subscriptions.values import expiry_fields, lifetime, status_key, traffic
from tests.native_panel_fixtures import detail

NOW = datetime(2026, 12, 15, tzinfo=UTC)
SECONDS = int(NOW.timestamp())


@pytest.fixture
async def copy(tmp_path):
    db = Database(tmp_path / "values.sqlite")
    await migrate(db)
    content = ContentRepository(db)
    values = json.loads(
        (Path(__file__).parents[1] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await content.seed({k: RichText(v["text"]) for k, v in values.items()})
    return SqlCopy(content)


@pytest.mark.parametrize(
    "expiry,enabled,status",
    [
        (SECONDS - 1, True, "expired"),
        (SECONDS - 1, False, "expired"),
        (SECONDS, False, "expired"),
        (SECONDS + 1, False, "disabled"),
        (SECONDS + 1, True, "active"),
        (0, True, "active"),
        (0, False, "disabled"),
        (-1, True, "waiting"),
    ],
)
def test_expiry_takes_priority_over_enable_and_volume_is_not_an_access_status(
    expiry, enabled, status
):
    client = NativeClient.model_validate(detail(expiry=expiry, enable=enabled, volume=1, up=100))
    assert status_key(client, NOW) == status


async def test_native_seconds_and_unlimited_expiry_are_formatted_without_millisecond_guess(copy):
    expiry, days = await expiry_fields(
        copy, NativeClient.model_validate(detail(expiry=SECONDS + 86400)), NOW
    )
    assert expiry == "16.12.2026 03:00"
    assert days == "1 дн."
    assert await expiry_fields(copy, NativeClient.model_validate(detail(expiry=0)), NOW) == (
        "Бессрочная",
        "Бессрочная",
    )
    assert (
        await expiry_fields(copy, NativeClient.model_validate(detail(expiry=-1)), NOW)
        == ("После первого подключения",) * 2
    )


async def test_unrepresentable_native_date_is_unknown_instead_of_overflow_or_fake_date(copy):
    client = NativeClient.model_validate(detail(expiry=2**63 - 1))
    assert await expiry_fields(copy, client, NOW) == ("нет данных",) * 2


def test_native_reset_moves_current_counters_once_without_changing_lifetime():
    before = NativeClient.model_validate(
        detail(up=GIB, down=2 * GIB, totalUp=3 * GIB, totalDown=4 * GIB)
    )
    after = before.model_copy(
        update={"up": 0, "down": 0, "total_up": 4 * GIB, "total_down": 6 * GIB}
    )
    assert lifetime(before) == "10"
    assert lifetime(after) == "10"


async def test_finite_traffic_graph_is_bounded_even_when_native_usage_exceeds_quota(copy):
    client = NativeClient.model_validate(detail(volume=2 * GIB, up=3 * GIB, down=2 * GIB))
    assert (await traffic(copy, client)).text == "Трафик: 5 / 2 ГБ\n" + "▰" * 10
    unlimited = client.model_copy(update={"volume": 0})
    assert (await traffic(copy, unlimited)).text == "Трафик: безлимит"
