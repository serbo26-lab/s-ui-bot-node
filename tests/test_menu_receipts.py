"""Keyboard changes reuse shared delivery outcomes instead of creating repeated sends."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage, SendPhoto
from aiogram.types import Chat, KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove

from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.telegram.delivery.models import DeliveryConflict, DeliveryUnavailable
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.delivery.store import LEASE_TIME
from sui_bot.telegram.menu.receipts.models import Reason, fingerprint
from sui_bot.telegram.menu.receipts.repository import MenuReceipts
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository

NOW = datetime(2026, 12, 13, tzinfo=UTC)


def keyboard(label="Help"):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=label)]], resize_keyboard=True)


@pytest.fixture
async def menu(tmp_path):
    database = Database(tmp_path / "menu.sqlite")
    await migrations.migrate(database)
    await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=42, username=None, first_name="Test"), NOW
    )
    receipts, delivery = MenuReceipts(database), DeliveryRepository(database)
    state = SimpleNamespace(now=NOW, markup=keyboard(), allowed=True)
    bot = AsyncMock(spec=Bot)
    bot.return_value = Message(message_id=7, date=NOW, chat=Chat(id=42, type="private"))

    async def eligible(job):
        return state.allowed and await receipts.current(job, fingerprint(state.markup))

    return SimpleNamespace(
        database=database,
        receipts=receipts,
        delivery=delivery,
        state=state,
        bot=bot,
        runner=DeliveryRunner(bot, delivery, eligible, clock=lambda: state.now),
    )


async def prepare(menu, *, reason=Reason.PERIODIC, update=None, text="Updated menu", actor=42):
    return await menu.receipts.prepare(
        actor,
        menu.state.markup,
        [SendMessage(chat_id=actor, text=text, reply_markup=menu.state.markup)],
        reason=reason,
        now=menu.state.now,
        update_id=update,
    )


async def count(menu):
    async with (
        menu.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM telegram_delivery_jobs") as cursor,
    ):
        return (await cursor.fetchone())[0]


async def test_parallel_scans_commit_one_plan_and_restart_does_not_send_it_again(menu):
    jobs = await asyncio.gather(*(prepare(menu) for _ in range(6)))
    assert len({job.id for job in jobs}) == 1
    finished = await menu.runner.next(jobs[0].id)
    assert finished.phase == "done"
    menu.receipts = MenuReceipts(Database(menu.database.path))
    assert (await prepare(menu)).id == finished.id
    await menu.runner.next(finished.id)
    assert menu.bot.await_count == 1
    assert await count(menu) == 1


async def test_changed_rendered_keyboard_supersedes_unsent_old_plan(menu):
    old = await prepare(menu)
    menu.state.markup = keyboard("Subscriptions")
    new = await prepare(menu)
    assert new.id != old.id
    assert not await menu.receipts.current(old, fingerprint(keyboard()))
    assert (await menu.runner.next(old.id)).phase == "ready"
    menu.bot.assert_not_awaited()
    assert (await menu.runner.next(new.id)).phase == "done"
    assert menu.bot.await_args.args[0].reply_markup == menu.state.markup


async def test_new_request_is_distinct_after_reverting_to_a_previously_sent_keyboard(menu):
    original = await prepare(menu)
    await menu.runner.next(original.id)
    menu.state.markup = keyboard("Changed")
    other = await prepare(menu)
    await menu.runner.next(other.id)
    menu.state.markup = keyboard()
    reverted = await prepare(menu)
    assert len({original.id, other.id, reverted.id}) == 3
    await menu.runner.next(reverted.id)
    assert menu.bot.await_count == 3


async def test_unrelated_copy_change_and_later_activity_do_not_resend_same_keyboard(menu):
    job = await prepare(menu)
    await menu.runner.next(job.id)
    assert (await prepare(menu, text="Different status text")).id == job.id
    assert (await prepare(menu, reason=Reason.EVENT, update=9)).id == job.id
    assert await count(menu) == 1


async def test_noop_event_replay_cannot_override_a_later_keyboard_change(menu):
    original = await prepare(menu)
    await menu.runner.next(original.id)
    await prepare(menu, reason=Reason.EVENT, update=9)
    menu.state.markup = keyboard("Changed")
    changed = await prepare(menu)
    await menu.runner.next(changed.id)
    assert await prepare(menu, reason=Reason.EVENT, update=9) is None
    assert await prepare(menu, reason=Reason.EXPLICIT, update=8) is None
    assert (await menu.receipts.pending(42)).id == changed.id
    assert await count(menu) == 2


async def test_explicit_menu_is_delivered_each_new_command_but_one_update_replays(menu):
    first = await prepare(menu, reason=Reason.EXPLICIT, update=11)
    await menu.runner.next(first.id)
    assert (await prepare(menu, reason=Reason.EXPLICIT, update=11)).id == first.id
    second = await prepare(menu, reason=Reason.EXPLICIT, update=12)
    assert second.id != first.id
    await menu.runner.next(second.id)
    assert menu.bot.await_count == 2
    assert await prepare(menu, reason=Reason.EXPLICIT, update=11) is None
    assert (await menu.receipts.pending(42)).id == second.id


async def test_current_update_cannot_reuse_delivery_identity_with_changed_copy(menu):
    await prepare(menu, reason=Reason.EXPLICIT, update=11)
    with pytest.raises(DeliveryConflict):
        await prepare(menu, reason=Reason.EXPLICIT, update=11, text="Different request")
    assert await count(menu) == 1


@pytest.mark.parametrize("mode", [Reason.PERIODIC, Reason.EVENT])
async def test_scan_or_event_does_not_replace_an_inflight_send(menu, mode):
    job = await prepare(menu)
    claim = await menu.delivery.claim(job.id, now=NOW)
    assert claim is not None
    menu.state.markup = keyboard("Changed")
    result = await prepare(menu, reason=mode, update=1 if mode == Reason.EVENT else None)
    assert result.id == job.id
    assert result.phase == "inflight"
    assert await count(menu) == 1


async def test_explicit_request_during_inflight_delivery_reports_busy_without_partial_write(menu):
    job = await prepare(menu)
    await menu.delivery.claim(job.id, now=NOW)
    with pytest.raises(DeliveryUnavailable):
        await prepare(menu, reason=Reason.EXPLICIT, update=2)
    assert await count(menu) == 1


async def test_interrupted_send_becomes_ambiguous_and_periodic_scan_never_blindly_repeats(menu):
    job = await prepare(menu)
    await menu.delivery.claim(job.id, now=NOW)
    menu.state.now += LEASE_TIME + timedelta(seconds=1)
    pending = await prepare(menu)
    assert pending.id == job.id
    assert pending.phase == "ambiguous"
    assert await count(menu) == 1
    fresh = await prepare(menu, reason=Reason.EVENT, update=3)
    assert fresh.id != job.id
    assert await prepare(menu, reason=Reason.EVENT, update=3) == fresh


@pytest.mark.parametrize("failure", ["network", "forbidden"])
async def test_terminal_failure_is_not_recreated_by_scans_but_new_interaction_can_refresh(
    menu, failure
):
    job = await prepare(menu)
    method = SendMessage(chat_id=42, text="Synthetic")
    error = (
        TelegramNetworkError(method=method, message="Synthetic network failure")
        if failure == "network"
        else TelegramForbiddenError(method=method, message="Synthetic rejection")
    )
    menu.bot.side_effect = error
    result = await menu.runner.next(job.id)
    assert result.phase in {"failed", "ambiguous"}
    assert (await prepare(menu)).id == job.id
    assert await count(menu) == 1
    menu.bot.side_effect = None
    fresh = await prepare(menu, reason=Reason.EVENT, update=4)
    assert fresh.id != job.id
    assert (await menu.runner.next(fresh.id)).phase == "done"


async def test_retry_after_reuses_same_plan_and_shared_scheduler(menu):
    job = await prepare(menu)
    menu.bot.side_effect = TelegramRetryAfter(
        method=SendMessage(chat_id=42, text="Synthetic"), message="Synthetic retry", retry_after=10
    )
    assert (await menu.runner.next(job.id)).phase == "ready"
    menu.bot.side_effect = None
    assert (await prepare(menu)).id == job.id
    await menu.runner.next(job.id)
    assert menu.bot.await_count == 1
    menu.state.now += timedelta(seconds=10)
    assert (await menu.runner.next(job.id)).phase == "done"
    assert menu.bot.await_count == 2


async def test_revoked_access_and_changed_current_markup_are_checked_before_transport(menu):
    job = await prepare(menu)
    menu.state.allowed = False
    await menu.runner.next(job.id)
    menu.bot.assert_not_awaited()
    menu.state.allowed = True
    menu.state.markup = keyboard("Changed")
    await menu.runner.next(job.id)
    menu.bot.assert_not_awaited()


async def test_menu_removal_is_a_distinct_rendered_state(menu):
    first = await prepare(menu)
    await menu.runner.next(first.id)
    menu.state.markup = ReplyKeyboardRemove(remove_keyboard=True)
    removed = await prepare(menu)
    assert removed.id != first.id
    await menu.runner.next(removed.id)
    assert isinstance(menu.bot.await_args.args[0].reply_markup, ReplyKeyboardRemove)


async def test_unknown_actor_does_not_create_a_parallel_registry_or_plan(menu):
    with pytest.raises(DeliveryUnavailable):
        await prepare(menu, actor=43)
    assert await count(menu) == 0
    assert await CustomerRepository(menu.database).get(43) is None


async def test_failed_intent_write_rolls_back_the_already_enqueued_shared_plan(menu, monkeypatch):
    from sui_bot.telegram.menu.receipts import repository

    original = repository.store.enqueue

    async def broken(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("Synthetic failure after enqueue")

    monkeypatch.setattr(repository.store, "enqueue", broken)
    with pytest.raises(RuntimeError, match="Synthetic failure"):
        await prepare(menu)
    assert await count(menu) == 0
    assert await menu.receipts.pending(42) is None


async def test_recipient_scan_uses_existing_keyboards_and_stable_keyset(menu):
    customers = CustomerRepository(menu.database)
    for actor in (5, 90):
        await customers.observe(
            TelegramIdentity(telegram_id=actor, username=None, first_name="Test"), NOW
        )
    assert await menu.receipts.recipients() == ()
    for actor in (5, 42, 90):
        await prepare(menu, actor=actor)
    key = fingerprint(menu.state.markup)
    assert await menu.receipts.recipients(limit=2) == ((5, key), (42, key))
    assert await menu.receipts.recipients(after=42, limit=2) == ((90, key),)
    assert await menu.receipts.recipients(after=90) == ()


@pytest.mark.parametrize(
    "arguments", [{"after": -1}, {"after": True}, {"limit": 0}, {"limit": 129}]
)
async def test_invalid_scan_boundaries_fail_before_sql(menu, arguments):
    with pytest.raises(ValueError, match="directory page"):
        await menu.receipts.recipients(**arguments)


@pytest.mark.parametrize(
    "mode,update", [(Reason.EVENT, None), (Reason.EXPLICIT, False), (Reason.PERIODIC, 1)]
)
async def test_invalid_source_identity_creates_no_plan(menu, mode, update):
    with pytest.raises(ValueError):
        await prepare(menu, reason=mode, update=update)
    assert await count(menu) == 0


@pytest.mark.parametrize(
    "invalid", ["empty", "wrong_actor", "missing_keyboard", "photo", "early_keyboard"]
)
async def test_non_menu_or_mismatched_delivery_plans_are_rejected(menu, invalid):
    methods = {
        "empty": [],
        "wrong_actor": [SendMessage(chat_id=43, text="Test", reply_markup=menu.state.markup)],
        "missing_keyboard": [SendMessage(chat_id=42, text="Test")],
        "photo": [SendPhoto(chat_id=42, photo="synthetic-file-id")],
        "early_keyboard": [
            SendMessage(chat_id=42, text="First", reply_markup=menu.state.markup),
            SendMessage(chat_id=42, text="Last", reply_markup=menu.state.markup),
        ],
    }[invalid]
    with pytest.raises(ValueError):
        await menu.receipts.prepare(42, menu.state.markup, methods, reason=Reason.PERIODIC, now=NOW)
    assert await count(menu) == 0


async def test_multiple_chunks_keep_entities_and_put_keyboard_only_on_final_message(menu):
    from aiogram.types import MessageEntity

    methods = [
        SendMessage(
            chat_id=42, text="First", entities=[MessageEntity(type="bold", offset=0, length=5)]
        ),
        SendMessage(chat_id=42, text="Last", reply_markup=menu.state.markup),
    ]
    job = await menu.receipts.prepare(
        42, menu.state.markup, methods, reason=Reason.PERIODIC, now=NOW
    )
    await menu.runner.next(job.id)
    await menu.runner.next(job.id)
    first, last = [call.args[0] for call in menu.bot.await_args_list]
    assert first.reply_markup is None
    assert first.entities[0].type == "bold"
    assert last.reply_markup == menu.state.markup


async def test_schema24_upgrade_preserves_policy_and_customer_without_initial_delivery(
    tmp_path, monkeypatch
):
    from sui_bot.features.models import Feature
    from sui_bot.features.repository import FeatureRepository

    database = Database(tmp_path / "upgrade.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:24])
        await migrations.migrate(database)
    customer = await CustomerRepository(database).observe(
        TelegramIdentity(telegram_id=42, username=None, first_name="Test"), NOW
    )
    policy = FeatureRepository(database)
    original = await policy.get()
    expected = await policy.configure(Feature.TRIAL, False, expected_revision=original.revision)
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await policy.get() == expected
    assert await CustomerRepository(database).get(42) == customer
    assert await MenuReceipts(database).pending(42) is None
    assert await MenuReceipts(database).recipients() == ()
