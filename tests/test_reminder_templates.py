"""One exact native renderer covers all agreed reminder slots without any send."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetMe

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.repository import ContentRepository
from sui_bot.reminders.models import Kind, QueueItem, Stage
from sui_bot.reminders.settings import ReminderSettings
from sui_bot.reminders.templates import TEMPLATES, VARIABLES, NoticeTemplate, notice_template
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.reminders.rendering import ReminderRenderer, remaining
from sui_bot.telegram.templates import PreviewUnavailable, bot_template
from tests.support.telegram_app import create_harness
from tests.test_direct_message_upgrade import snapshot
from tests.test_reminder_policy import target
from tests.trial_fixtures import NOW


@pytest.fixture
async def renderer(tmp_path):
    app = await create_harness(tmp_path)
    copy = SqlCopy(ContentRepository(app.database))
    yield ReminderRenderer(copy, app.bot, ReminderSettings(app.database), clock=lambda: NOW), app
    await app.bot.session.close()


def test_exact_eleven_slots_keep_kind_stage_and_informational_identity():
    assert len(TEMPLATES) == 11
    expected_variables = {"subscription_name", "tariff", "expires_at", "remaining", "bot_name"}
    assert set(VARIABLES) == expected_variables
    for key, selected in TEMPLATES.items():
        assert notice_template(key) == selected
        row = QueueItem(target(kind=selected.kind), selected.stage, selected.informational)
        assert NoticeTemplate.for_item(row).key == key
    with pytest.raises(ValueError):
        notice_template("reminders.notice.unknown")


@pytest.mark.parametrize(
    "kind,stage,information",
    [
        (Kind.PAID, Stage.EXPIRED, True),
        (Kind.TRIAL, Stage.FIRST, True),
        (Kind.PAID, Stage.FIRST, "false"),
        ("paid", Stage.FIRST, False),
        (Kind.TRIAL, "expired", False),
    ],
)
def test_invalid_variants_cannot_silently_select_another_template(kind, stage, information):
    with pytest.raises(ValueError):
        NoticeTemplate(kind, stage, information)


@pytest.mark.parametrize(
    "delta,expected",
    [
        (-1, "Срок закончился"),
        (0, "Срок закончился"),
        (1, "1 сек."),
        (60, "1 мин."),
        (61, "1 мин."),
        (3600, "1 ч."),
        (43200, "12 ч."),
        (86400, "1 дн."),
        (90061, "1 дн. 1 ч."),
    ],
)
async def test_remaining_is_current_duration_not_a_fixed_stage_countdown(renderer, delta, expected):
    service, _ = renderer
    assert await remaining(service.copy, int(NOW.timestamp()) + delta, NOW) == expected


async def test_subsecond_remaining_does_not_report_premature_expiry(renderer):
    service, _ = renderer
    observed = NOW + timedelta(microseconds=900000)
    assert await remaining(service.copy, int(NOW.timestamp()) + 1, observed) == "1 сек."
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError, match="timezone"):
        await remaining(service.copy, 1, naive)


async def test_all_previews_are_readonly_and_use_the_same_real_renderer(renderer):
    service, app = renderer
    before = await snapshot(app.database)
    text = RichText("{subscription_name} | {tariff} | {expires_at} | {remaining} | {bot_name}")
    for key, selected in TEMPLATES.items():
        value = await service.preview(key, text)
        assert "Пример подписки" in value.text
        assert "Example Bot" in value.text
        assert "{" not in value.text
        if selected.stage == Stage.EXPIRED:
            assert "Срок закончился" in value.text
    assert await snapshot(app.database) == before
    assert [call.__api_method__ for call in app.session.calls] == ["getMe"]


async def test_actual_item_preserves_identity_and_formats_short_label_and_remaining(renderer):
    service, _ = renderer
    name = "🦉 sample" + "Full example " * 20 + "last"
    label = "🦉 sample…last"
    row = QueueItem(
        target(name=name, tariff="Example plan", expiry=int(NOW.timestamp()) + 61), Stage.FOURTH
    )
    variable = "{subscription_name}"
    text = RichText(variable + " · {remaining}", (Entity("bold", 0, utf16_length(variable)),))
    rendered = await service.render(text, row, now=NOW)
    assert row.target.name == name
    assert rendered.text == label + " · 1 мин."
    assert rendered.entities == (Entity("bold", 0, utf16_length(label)),)
    later = await service.render(text, row, now=NOW + timedelta(seconds=2))
    assert later.text == label + " · 59 сек."


async def test_verified_bot_name_cannot_be_overridden_by_additional_values(renderer):
    _, app = renderer
    rendered = await bot_template(
        app.bot,
        RichText("{bot_name}: {subscription_name}"),
        values={"bot_name": "Wrong name", "subscription_name": "Example"},
    )
    assert rendered.text == "Example Bot: Example"


async def test_render_rejects_unknown_variables_entity_splits_and_invalid_expiry(
    renderer,
):
    service, _ = renderer
    row = QueueItem(target(expiry=int(NOW.timestamp()) + 60), Stage.FOURTH)
    unknown = RichText("{unsupported}")
    with pytest.raises(ValueError, match="Missing content variable"):
        await service.render(unknown, row, now=NOW)
    broken = RichText("{subscription_name}", (Entity("bold", 0, 3),))
    with pytest.raises(ValueError, match="boundary"):
        await service.render(broken, row, now=NOW)
    for expiry in (0, -1, 2**63 - 1):
        invalid = replace(row, target=replace(row.target, expiry=expiry))
        with pytest.raises(ValueError):
            await service.render(RichText("Example"), invalid, now=NOW)


async def test_custom_sql_units_and_sample_values_are_used_without_reset(renderer):
    service, _ = renderer
    content = service.copy.content
    await content.update(
        "reminders.preview.subscription_name", RichText("Edited sample"), expected_revision=1
    )
    await content.update(
        "reminders.remaining.hours", RichText("{count} example hours"), expected_revision=1
    )
    result = await service.preview(
        "reminders.notice.paid.before_4", RichText("{subscription_name}: {remaining}")
    )
    assert result.text == "Edited sample: 12 example hours"


async def test_identity_read_failure_is_unavailable_instead_of_a_fabricated_bot_name(
    renderer, monkeypatch
):
    service, app = renderer
    failure = TelegramNetworkError(method=GetMe(), message="Synthetic identity read failure")
    monkeypatch.setattr(app.bot, "me", AsyncMock(side_effect=failure))
    value = RichText("{bot_name}")
    with pytest.raises(PreviewUnavailable):
        await service.preview("reminders.notice.paid.before_1", value)


async def test_unrenderable_sample_does_not_make_a_valid_template_invalid(renderer):
    service, app = renderer
    async with app.database.transaction() as connection:
        await connection.execute(
            "UPDATE reminder_settings SET intervals_json=?",
            ("[9223372036854775807,172800,86400,43200]",),
        )
    value = RichText("{subscription_name}")
    with pytest.raises(PreviewUnavailable):
        await service.preview("reminders.notice.paid.before_1", value)
    item = QueueItem(target(expiry=int(NOW.timestamp()) + 60), Stage.FOURTH)
    assert (await service.render(value, item, now=NOW)).text == item.target.name
