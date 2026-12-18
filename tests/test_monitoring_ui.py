"""The actual composition uses one SQL card and observes only configured real entry routes."""

from datetime import UTC, datetime

import pytest
from aiogram.types import User

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.monitoring.models import Event, Period
from sui_bot.monitoring.repository import Monitoring
from sui_bot.prototype.composition import compose
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.monitoring.views import ROUTE, MonitoringViews, MonitorParams
from tests.support.telegram_app import create_harness

CUSTOMER = User(id=2, is_bot=False, first_name="Example customer")


@pytest.fixture
async def app(tmp_path):
    result = await create_harness(tmp_path, test_users=(2,))
    try:
        yield result
    finally:
        await result.bot.session.close()


async def test_monitoring_is_first_admin_entry_and_period_switches_keep_one_card_and_parent(app):
    await app.text("/admin")
    assert next(iter((await app.view()).state.actions)) == "monitoring"
    await app.click("monitoring")
    message = app.session.card_id
    assert (await app.view()).state.route == ROUTE
    assert "Активных в боте" in app.card_text(focused=True)
    for action in ("week", "month", "all", "today"):
        await app.click(action)
        assert app.session.card_id == message
        assert (await app.view()).state.params == {"period": action}
    await app.click("all")
    assert "Новых:" not in app.card_text(focused=True)
    assert "Активных в боте:" not in app.card_text(focused=True)
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_real_entry_flags_count_customer_events_and_summary_excludes_admin(app):
    await app.text("/start", actor=CUSTOMER)
    await app.text("/menu", actor=CUSTOMER)
    await app.text("/faq", actor=CUSTOMER)
    await app.text("/support", actor=CUSTOMER)
    await app.text("/trial", actor=CUSTOMER)
    await app.text("/profile", actor=CUSTOMER)
    await app.text("/catalog", actor=CUSTOMER)
    await app.text("/start")
    current = await Monitoring(app.database, (1,)).read(
        Period.TODAY,
        now=datetime.now(UTC),
        timezone=SqlCopy(ContentRepository(app.database)).timezone,
    )
    assert current.users.total == 1
    assert current.users.active == 1
    counts = dict(current.events)
    assert [counts[key].value for key in (Event.START, Event.MENU, Event.FAQ, Event.SUPPORT)] == [
        1,
        1,
        1,
        1,
    ]
    assert counts[Event.PURCHASE_OPEN].value == 1
    assert counts[Event.PROFILE].value == 1
    assert counts[Event.TRIAL_OPEN].value == 1
    assert current.trials_issued.value == 0
    assert current.money.payments == 0


async def test_reconstruction_keeps_period_and_stale_or_nonadmin_callback_is_rejected(app):
    await app.text("/admin")
    await app.click("monitoring")
    stale = app.button_data("week")
    await app.click("month")
    app.dispatcher = compose(app.bot, app.database, app.settings)
    await app.click("refresh")
    assert (await app.view()).state.params == {"period": "month"}
    await app.click("week", data=stale)
    assert (await app.view()).state.params == {"period": "month"}
    await app.click("refresh", actor=CUSTOMER)
    assert (await app.view()).state.params == {"period": "month"}


async def test_sql_native_entities_survive_and_seeding_does_not_restore_replaced_copy(app):
    content = ContentRepository(app.database)
    original = await content.snapshot("monitoring.body")
    value = RichText("Changed {payments}", (Entity("bold", 0, 7),))
    await content.update(original.key, value, original.revision)
    await app.text("/admin")
    await app.click("monitoring")
    assert app.card_text(focused=True).startswith("Мониторинг")
    assert "Changed" in app.card_text(focused=True)
    view = await MonitoringViews(Monitoring(app.database, (1,)), SqlCopy(content)).build(
        MonitorParams()
    )
    assert Entity("bold", 0, 7) in view.body.entities
    await content.seed({"monitoring.body": RichText("Lost")})
    assert (await content.get("monitoring.body")) == value


async def test_missing_database_source_renders_unavailable_without_zero_statistics(app):
    await app.text("/admin")
    async with app.database.transaction() as connection:
        await connection.execute("DROP TABLE monitoring_events")
    await app.click("monitoring")
    body = app.card_text(focused=True)
    assert "Не удалось получить" in body
    assert "Всего в базе: 0" not in body
    assert "Подтверждённые оплаты: 0" not in body


async def test_withdrawn_entry_is_not_counted_as_an_admitted_action(app):
    await app.text("/start", actor=CUSTOMER)
    features = FeatureRepository(app.database)
    await features.configure(Feature.FAQ, False, expected_revision=(await features.get()).revision)
    await app.text("/faq", actor=CUSTOMER)
    report = await Monitoring(app.database, (1,)).read(
        Period.TODAY,
        now=datetime.now(UTC),
        timezone=SqlCopy(ContentRepository(app.database)).timezone,
    )
    assert dict(report.events)[Event.FAQ].value == 0


async def test_unallowed_actor_does_not_enter_registry_or_counter(app):
    await app.text("/start", actor=User(id=3, is_bot=False, first_name="Unallowed example"))
    report = await Monitoring(app.database, (1,)).read(
        Period.TODAY,
        now=datetime.now(UTC),
        timezone=SqlCopy(ContentRepository(app.database)).timezone,
    )
    assert report.users.total == 0
    assert dict(report.events)[Event.START].value == 0


async def test_failed_counter_admission_does_not_run_the_section_handler(app):
    async with app.database.transaction() as connection:
        await connection.execute("DROP TABLE monitoring_events")
    await app.text("/start", actor=CUSTOMER)
    assert "Не удалось обработать вход" in app.card_text()


async def test_sales_detail_round_trip_keeps_period_and_current_message(app):
    await app.text("/admin")
    await app.click("monitoring")
    await app.click("week")
    message = app.session.card_id
    assert "Подтверждённые оплаты:" in app.card_text()
    assert "Открытий:" not in app.card_text()
    await app.click("toggle")
    assert "Открытий:" in app.card_text()
    assert "Подтверждённые оплаты:" not in app.card_text()
    app.dispatcher = compose(app.bot, app.database, app.settings)
    await app.click("refresh")
    assert (await app.view()).state.params == {"period": "week", "details": True}
    await app.click("toggle")
    assert (await app.view()).state.params == {"period": "week"}
    assert "Подтверждённые оплаты:" in app.card_text()
    assert app.session.card_id == message
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"
