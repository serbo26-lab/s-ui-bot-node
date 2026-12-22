"""Native expiry and traffic presentation use exact panel seconds and counter semantics."""

import json
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.quantities import GIB
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.catalog.period_values import period_fields, quota_label
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.subscriptions.values import (
    expiry_fields,
    lifetime_bytes,
    reset_policy,
    status_key,
    traffic,
)
from sui_bot.telegram.traffic import with_sizes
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
def test_expiry_and_enable_precedence_with_unlimited_traffic(expiry, enabled, status):
    client = NativeClient.model_validate(detail(expiry=expiry, enable=enabled, volume=0, up=100))
    assert status_key(client, NOW) == status


async def test_native_seconds_and_unlimited_expiry_are_formatted_without_millisecond_guess(copy):
    expiry, days = await expiry_fields(
        copy, NativeClient.model_validate(detail(expiry=SECONDS + 86400)), NOW
    )
    assert expiry == "16.12.2026 03:00"
    assert days == "1 дн."
    _, one_second = await expiry_fields(
        copy, NativeClient.model_validate(detail(expiry=SECONDS + 1)), NOW
    )
    assert one_second == "1 сек."
    assert await expiry_fields(copy, NativeClient.model_validate(detail(expiry=0)), NOW) == (
        "Бессрочная",
        "без ограничения",
    )
    assert await expiry_fields(copy, NativeClient.model_validate(detail(expiry=-1)), NOW) == (
        "После первого подключения",
        "отсчёт ещё не начался",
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
    assert lifetime_bytes(before) == 10 * GIB
    assert lifetime_bytes(after) == 10 * GIB


async def test_finite_traffic_graph_is_bounded_even_when_native_usage_exceeds_quota(copy):
    client = NativeClient.model_validate(detail(volume=2 * GIB, up=3 * GIB, down=2 * GIB))
    assert (await traffic(copy, client)).text == "Трафик: 5 ГБ из 2 ГБ\n" + "▰" * 10
    unlimited = client.model_copy(update={"volume": 0})
    assert (await traffic(copy, unlimited)).text == "Трафик: безлимит"


@pytest.mark.parametrize("volume,enabled", [(0, True), (1024, False)])
async def test_reset_rows_are_hidden_without_a_finite_cyclic_quota(copy, volume, enabled):
    client = NativeClient.model_validate(detail(volume=volume, autoReset=enabled))
    assert (await reset_policy(copy, client)).text == ""


async def test_native_reset_interval_and_exact_next_reset_are_displayed(copy):
    client = NativeClient.model_validate(
        detail(volume=1024, autoReset=True, resetDays=30, nextReset=SECONDS + 86400)
    )
    assert (
        await reset_policy(copy, client)
    ).text == "\nИнтервал сброса: 30 дн.\nСледующий сброс: 16.12.2026 03:00"


@pytest.mark.parametrize("next_reset", [0, -1, 2**63 - 1])
async def test_unknown_reset_date_is_not_guessed(copy, next_reset):
    client = NativeClient.model_validate(
        detail(volume=1024, autoReset=True, resetDays=0, nextReset=next_reset)
    )
    assert (
        await reset_policy(copy, client)
    ).text == "\nИнтервал сброса: нет данных\nСледующий сброс: нет данных"


@pytest.mark.parametrize(
    "value,display",
    [
        (1, "1 Б"),
        (1024, "1 КБ"),
        (2**20, "1 МБ"),
        (GIB // 200, "5,12 МБ"),
    ],
)
async def test_small_usage_and_quota_keep_nonzero_values_after_reset(copy, value, display):
    client = NativeClient.model_validate(
        detail(volume=value, up=value, down=0, totalUp=0, totalDown=0)
    )
    assert (await traffic(copy, client)).text == f"Трафик: {display} из {display}\n" + "▰" * 10
    assert lifetime_bytes(client) == value
    reset = client.model_copy(update={"up": 0, "total_up": value})
    assert lifetime_bytes(reset) == value
    assert (await traffic(copy, reset)).text == f"Трафик: 0 Б из {display}\n" + "▱" * 10


@pytest.mark.parametrize(
    "value,label", [(1, "1 Б"), (1024, "1 КБ"), (2**20, "1 МБ"), (2**30, "1 ГБ")]
)
async def test_automatic_units_preserve_the_scale_of_each_counter(copy, value, label):
    client = NativeClient.model_validate(detail(up=value, down=0, volume=2 * GIB))
    assert f"{label} из 2 ГБ" in (await traffic(copy, client)).text


async def test_units_do_not_duplicate_a_custom_fixed_suffix(copy):
    await copy.content.update("access.traffic.finite", RichText("Custom {used} / {limit} GiB"), 1)
    client = NativeClient.model_validate(detail(up=GIB // 2, down=0, volume=2 * GIB))
    assert (await traffic(copy, client)).text == "Custom 0,5 / 2 GiB"


@pytest.mark.parametrize(
    "seconds,label",
    [(90061, "1 дн. 1 ч."), (86459, "1 дн."), (3670, "1 ч. 1 мин."), (119, "1 мин.")],
)
async def test_access_countdown_omits_small_remainders(copy, seconds, label):
    card = NativeClient.model_validate(detail(expiry=SECONDS + seconds))
    assert (await expiry_fields(copy, card, NOW))[1] == label


@pytest.mark.parametrize("value", ["1", "1,001", "1,004", "5,555", f"1,{1:09d}", f"2,{10**9 - 1}"])
async def test_agreed_quota_keeps_all_input_digits_but_usage_is_compact(copy, value):
    form = PeriodValues(price_minor=10025).capture(PeriodField.QUOTA, value)
    amount = form.quota_bytes
    fields = await period_fields(copy, form)
    assert fields["quota"] == f"{value} ГБ"
    assert fields["price"] == "100,25"
    client = NativeClient.model_validate(detail(up=GIB + 100, down=0, volume=amount))
    assert f"1 ГБ из {value} ГБ" in (await traffic(copy, client)).text
    await copy.content.update("access.traffic.finite", RichText("Custom {used} / {limit} GiB"), 1)
    assert (await traffic(copy, client)).text == f"Custom 1 / {value} GiB"


@pytest.mark.parametrize(
    "amount", [1, 1023, 1024, 1025, 2**20 - 1, 2**20, 2**20 + 1, GIB - 1, GIB + 7, 2**63 - 1]
)
async def test_quota_labels_resolve_to_the_same_byte_across_unit_boundaries(copy, amount):
    number, unit = (await quota_label(copy, amount)).split()
    scale = {"Б": 1, "КБ": 1024, "МБ": 2**20, "ГБ": GIB}[unit]
    exact = Decimal(number.replace(",", ".")) * scale
    assert exact.to_integral_value(rounding=ROUND_HALF_UP) == amount
    assert await quota_label(copy, 0) == "Безлимит"
    assert await quota_label(copy, None) == "Не задано"


async def test_custom_commercial_label_preserves_numeric_gib_and_one_suffix(copy):
    value = PeriodValues().capture(PeriodField.QUOTA, "1,004").quota_bytes
    await copy.content.update("catalog.period.finite", RichText("{value} GiB"), 1)
    assert await quota_label(copy, value) == "1,004 GiB"
    assert (await with_sizes(copy, "trial.quota", {"value": value})).text == "1,004 ГБ"
    await copy.content.update("trial.quota", RichText("{value} GiB"), 1)
    assert (await with_sizes(copy, "trial.quota", {"value": value})).text == "1,004 GiB"


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({"down": 59}, "active"),
        ({}, "exhausted"),
        ({"down": 61}, "exhausted"),
        ({"expiry": SECONDS}, "expired"),
        ({"delayStart": True}, "exhausted"),
        ({"enable": False}, "disabled"),
        ({"enable": False, "quota_paused": True}, "exhausted"),
        ({"enable": False, "quota_paused": True, "volume": 101}, "disabled"),
        ({"up": 0, "down": 0, "totalUp": 200, "totalDown": 500}, "active"),
    ],
)
def test_current_quota_status(changes, expected):
    client = NativeClient.model_validate(detail(volume=100, up=40, down=60) | changes)
    assert status_key(client, NOW) == expected
