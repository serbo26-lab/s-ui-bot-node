"""One dispatcher composes confirmation, actual shared sends and current owned callbacks."""

import asyncio
from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
from aiogram.types import User

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.reminders.history import HistoryKind, ReminderHistory
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.reminders.reading import ReminderSource
from sui_bot.restrictions.repository import Restrictions
from sui_bot.telegram.reminders.delivery_controller import SEND
from sui_bot.telegram.reminders.history_views import HISTORY, STATISTICS
from sui_bot.telegram.reminders.params import HOME
from sui_bot.telegram.reminders.sending import NOTICE, ReminderDeliveries
from sui_bot.telegram.reminders.worker import ReminderWorker
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS
from sui_bot.trials.reading import TrialReads
from tests.native_panel_fixtures import detail
from tests.test_reminder_admin_ui import app as app
from tests.test_reminder_admin_ui import open_reminders


def sender(app):
    restrictions = Restrictions(app.database, app.settings.is_administrator)

    async def allowed(actor):
        return (
            app.settings.is_allowed_test_actor(actor)
            and not (await restrictions.read(actor)).blocked
        )

    panel = app.panel
    queue = ReminderQueue(
        ReminderSource(
            panel, CatalogMarkers(app.database), TrialReads(app.database, panel, panel.settings.key)
        ),
        app.database,
    )
    return ReminderDeliveries(
        app.database,
        queue,
        ScreenPublisher(app.bot, NavigationRepository(app.database)),
        allowed,
        administrator=app.settings.is_administrator,
    )


async def manual_runs(app):
    async with (
        app.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM reminder_runs WHERE source='manual'") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_manual_check_requires_confirmation_and_old_confirmation_cannot_launch_twice(app):
    message = await open_reminders(app)
    await app.click("send_check")
    assert (await app.view()).state.route == SEND
    assert await manual_runs(app) == 0
    await app.click("back")
    assert (await app.view()).state.route == HOME
    assert await manual_runs(app) == 0
    await app.click("send_check")
    old_send = app.button_data("send")
    await app.click("send")
    assert await manual_runs(app) == 1
    assert (await app.view()).state.route == HISTORY
    assert "Ожидает запуска" in app.card_text(focused=True)
    await app.click("send", data=old_send)
    assert await manual_runs(app) == 1
    assert app.session.card_id == message


async def test_confirmed_pass_and_automatic_pass_share_receipts_and_native_clients_are_unchanged(
    app,
):
    expiry = int(datetime.now(UTC).timestamp()) + 600
    card = detail(id=10, name="Example owned reminder", desc="TGID=1 PLAN=example", expiry=expiry)
    app.panel.cards = [card]
    message = await open_reminders(app)
    await app.click("send_check")
    await app.click("send")
    delivery = sender(app)
    await delivery.tick()
    # The last shared fixed-target call installs owner-bound notice controls.
    assert (await app.view()).state.route == NOTICE
    await app.click("subscription")
    assert (await app.view()).state.route == SUBSCRIPTIONS
    assert "Example owned reminder" in app.card_text()
    app.session.focus(message)
    await app.click("refresh")
    assert (await app.view()).state.route == HISTORY
    assert "Проверка завершена" in app.card_text()
    await app.click("back")
    await app.click("history_sent")
    assert "Example owned reminder" in app.card_text()
    await app.click("back")
    await app.click("statistics")
    assert (await app.view()).state.route == STATISTICS
    assert "Отправлено полностью: 1" in app.card_text()
    assert app.panel.cards == [card]
    assert app.panel.writes == []


async def test_lost_owner_cannot_open_another_users_subscription_from_old_notice(app):
    app.panel.cards = [
        detail(id=10, desc="TGID=1 PLAN=example", expiry=int(datetime.now(UTC).timestamp()) + 600)
    ]
    await sender(app).tick()
    assert (await app.view()).state.route == NOTICE
    app.panel.cards = [
        detail(id=10, desc="TGID=2 PLAN=example", expiry=int(datetime.now(UTC).timestamp()) + 600)
    ]
    await app.click("subscription")
    assert (await app.view()).state.route == NOTICE
    assert "недоступ" in app.session.calls[-1].text


async def test_histories_and_statistics_refresh_are_readonly_and_keep_exact_source(app):
    message = await open_reminders(app)
    for action in (
        "history_sent",
        "history_errors",
        "history_runs",
        "history_archive",
        "statistics",
    ):
        await app.click(action)
        assert "Записей пока нет" in app.card_text() or "Всего подготовлено: 0" in app.card_text()
        await app.click("refresh")
        await app.click("back")
        assert (await app.view()).state.route == HOME
    assert await manual_runs(app) == 0
    assert app.session.card_id == message
    assert app.panel.writes == []


async def test_nonadministrator_cannot_confirm_a_manual_pass(app):
    await open_reminders(app)
    await app.click("send_check")
    await app.click("send", actor=User(id=2, is_bot=False, first_name="Invented"))
    assert await manual_runs(app) == 0


async def test_empty_current_native_queue_completes_without_any_delivery(app):
    app.panel.cards = []
    await sender(app).tick()
    history = ReminderHistory(app.database)
    assert (await history.counts())["sent"] == 0
    runs = await history.page(HistoryKind.RUNS, 0)
    assert runs.runs[0].phase == "complete"
    assert runs.runs[0].candidates == 0


async def test_native_error_is_a_failed_run_not_successful_empty_observation(app):
    app.panel.failure = PanelError("transport_error")
    await sender(app).tick()
    history = ReminderHistory(app.database)
    runs = await history.page(HistoryKind.RUNS, 0)
    assert runs.runs[0].phase == "failed"
    assert runs.runs[0].candidates is None
    assert (await history.counts())["failed_runs"] == 1


async def test_worker_starts_one_owned_loop_and_shutdown_cancels_the_active_pass(app):
    service = sender(app)
    entered = asyncio.Event()

    async def waiting():
        entered.set()
        await asyncio.Event().wait()

    service.tick = AsyncMock(side_effect=waiting)
    worker = ReminderWorker(service)
    await worker.start()
    await entered.wait()
    with pytest.raises(RuntimeError, match="already running"):
        await worker.start()
    task = worker.task
    await worker.stop()
    assert worker.task is None
    assert task.cancelled()
    service.tick.assert_awaited_once()


@pytest.mark.parametrize("stale", ["none", "expiry", "feature"])
async def test_reminder_renew_action_is_scoped_to_unchanged_owned_access(app, stale):
    from types import SimpleNamespace
    from uuid import UUID

    from sui_bot.prototype.checkout import checkout_services
    from sui_bot.prototype.composition import compose
    from sui_bot.telegram.subscriptions.commerce import OPTIONS
    from tests.test_customer_checkout import Creator
    from tests.test_payment_evidence import MERCHANT

    app.panel.cards = [
        detail(id=10, desc="TGID=1 PLAN=example", expiry=int(datetime.now(UTC).timestamp()) + 600)
    ]
    creator = Creator()
    creator.merchant_id = UUID(MERCHANT)
    services = checkout_services(
        app.database,
        app.panel,
        SimpleNamespace(client=creator, worker=SimpleNamespace(wake=lambda _: None)),
        app.settings,
        "example_bot",
    )
    app.dispatcher = compose(
        app.bot, app.database, app.settings, panel=app.panel, checkout=services
    )
    await open_reminders(app)
    await app.click("send_check")
    await app.click("send")
    delivery = sender(app)
    delivery.commerce = True
    await delivery.tick()
    assert (await app.view()).state.route == NOTICE
    if stale == "expiry":
        app.panel.cards[0]["expiry"] += 10
    elif stale == "feature":
        async with app.database.transaction() as conn:
            await conn.execute("UPDATE feature_flags SET enabled=0 WHERE key='renew'")
    await app.click("renew")
    if stale == "none":
        assert (await app.view()).state.route == OPTIONS
        assert (await app.view()).state.params["client_id"] == 10
        await app.click("back")
        assert (await app.view()).state.route == SUBSCRIPTIONS
    else:
        assert (await app.view()).state.route != OPTIONS
    assert not creator.calls


async def test_special_trial_expiry_has_no_purchase_action(app):
    from sui_bot.reminders.models import Kind, QueueItem, Stage, Target

    delivery = sender(app)
    delivery.commerce = True
    target = Target("primary", 10, 1, Kind.TRIAL, "example", "test", 1)
    assert await delivery.offer(QueueItem(target, Stage.EXPIRED)) == "buy"
    assert await delivery.offer(QueueItem(target, Stage.EXPIRED, True)) is None


async def test_historical_reminders_are_readonly_and_page_with_real_admin_routing(app):
    async with app.database.transaction() as connection:
        await connection.executemany(
            "INSERT INTO historical_reminder_events VALUES(?,?,?,?,?)",
            [
                (
                    "delivery",
                    i,
                    1_700_000_000_000_000 + i,
                    "example",
                    '{"client_name":"Legacy ' + str(i) + '","delivery_status":"sent"}',
                )
                for i in range(9)
            ],
        )
    source = await open_reminders(app)
    await app.click("history_archive")
    assert (await app.view()).state.route == HISTORY
    assert "Архив напоминаний" in app.card_text()
    assert "Legacy 8" in app.card_text()
    assert "Legacy 0" not in app.card_text()
    await app.click("next")
    assert "Legacy 0" in app.card_text()
    await app.click("refresh")
    assert "Legacy 0" in app.card_text()
    await app.click("previous")
    assert "Legacy 8" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == HOME
    assert app.session.card_id == source
    assert await manual_runs(app) == 0
    assert app.panel.writes == []
