"""Persist actual Telegram outcomes and never blindly resend an interrupted send."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import (
    ClientDecodeError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramRetryAfter,
    TelegramServerError,
)
from aiogram.methods import (
    DeleteMessage,
    EditMessageText,
    SendMessage,
    SendPhoto,
    SendRichMessage,
)
from aiogram.types import (
    BufferedInputFile,
    Chat,
    InputMediaPhoto,
    InputRichBlockPhoto,
    InputRichMessage,
    Message,
    MessageEntity,
)

from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.telegram.delivery.models import DeliveryConflict, DeliveryUnavailable
from sui_bot.telegram.delivery.repository import DeliveryRepository
from sui_bot.telegram.delivery.requests import fixed_message_id, freeze, thaw
from sui_bot.telegram.delivery.runner import DeliveryRunner
from sui_bot.telegram.delivery.store import LEASE_TIME, MAX_ATTEMPTS

NOW = datetime(2026, 12, 12, tzinfo=UTC)
SCOPE = "support.sender"


def sent(identifier=10, *, chat=42):
    return Message(message_id=identifier, date=NOW, chat=Chat(id=chat, type="private"))


@pytest.fixture
async def delivery(tmp_path):
    database = Database(tmp_path / "delivery.sqlite")
    await migrate(database)
    repository = DeliveryRepository(database)
    clock = SimpleNamespace(now=NOW)
    bot, eligible = AsyncMock(spec=Bot), AsyncMock(return_value=True)
    bot.return_value = sent()
    runner = DeliveryRunner(bot, repository, eligible, clock=lambda: clock.now)
    return SimpleNamespace(
        database=database,
        repository=repository,
        clock=clock,
        bot=bot,
        runner=runner,
        eligible=eligible,
    )


async def enqueue(delivery, methods=None, *, reference="form-one", recipient=42, scope=SCOPE):
    return await delivery.repository.enqueue(
        scope,
        reference,
        recipient,
        methods or [SendMessage(chat_id=recipient, text="Synthetic reply")],
        now=NOW,
    )


async def step(delivery, job_id):
    async with (
        delivery.database.connect() as connection,
        connection.execute(
            "SELECT * FROM telegram_delivery_steps WHERE job_id=? ORDER BY ordinal", (job_id,)
        ) as cursor,
    ):
        return [dict(row) for row in await cursor.fetchall()]


async def test_concurrent_enqueue_retains_one_immutable_plan_and_replays_after_restart(delivery):
    jobs = await asyncio.gather(*(enqueue(delivery) for _ in range(6)))
    assert len({job.id for job in jobs}) == 1
    assert len(await step(delivery, jobs[0].id)) == 1
    restarted = DeliveryRepository(Database(delivery.database.path))
    replay = await restarted.enqueue(
        SCOPE, "form-one", 42, [SendMessage(chat_id=42, text="Synthetic reply")], now=NOW
    )
    assert replay == jobs[0]
    assert replay.phase == "ready"
    assert "Synthetic reply" not in repr(replay)
    assert "form-one" not in repr(replay)


async def test_changed_request_or_recipient_conflicts_without_overwriting_original(delivery):
    original = await enqueue(delivery)
    different = [SendMessage(chat_id=42, text="Changed")]
    with pytest.raises(DeliveryConflict):
        await enqueue(delivery, different)
    with pytest.raises(DeliveryConflict):
        await enqueue(delivery, recipient=43)
    assert await delivery.repository.get(original.id) == original


async def test_request_snapshot_preserves_native_entities_and_is_independent_of_later_mutation(
    delivery,
):
    original = SendMessage(
        chat_id=42,
        text="🌐 Help",
        entities=[MessageEntity(type="bold", offset=3, length=4)],
        parse_mode=None,
    )
    job = await enqueue(delivery, [original])
    original.text = "Changed after commit"
    await delivery.runner.next(job.id)
    request = delivery.bot.await_args.args[0]
    assert request.text == "🌐 Help"
    assert request.entities[0].offset == 3
    assert request.entities[0].length == 4
    assert request.parse_mode is None
    assert request.protect_content is None
    assert request.link_preview_options is None


async def test_concurrent_workers_send_each_step_once_then_resume_remaining_plan(delivery):
    job = await enqueue(
        delivery,
        [SendMessage(chat_id=42, text="First"), SendMessage(chat_id=42, text="Second")],
    )
    entered, release = asyncio.Event(), asyncio.Event()

    async def slow_send(method):
        entered.set()
        await release.wait()
        return sent(10)

    delivery.bot.side_effect = slow_send
    first = asyncio.create_task(delivery.runner.next(job.id))
    await entered.wait()
    other = await delivery.runner.next(job.id)
    assert other.phase == "inflight"
    assert delivery.bot.await_count == 1
    release.set()
    partial = await first
    assert partial.completed_steps == 1
    assert partial.phase == "ready"
    restarted = DeliveryRepository(Database(delivery.database.path))
    delivery.bot.side_effect = None
    delivery.bot.return_value = sent(11)
    runner = DeliveryRunner(delivery.bot, restarted, delivery.eligible, clock=lambda: NOW)
    complete = await runner.next(job.id)
    assert complete.phase == "done"
    assert [item.message_id for item in await restarted.known(job.id)] == [10, 11]
    assert delivery.bot.await_count == 2
    await runner.next(job.id)
    assert delivery.bot.await_count == 2


async def test_a_crashed_new_send_becomes_ambiguous_after_lease_and_is_not_resent(delivery):
    job = await enqueue(delivery)
    claimed = await delivery.repository.claim(job.id, now=NOW)
    assert claimed is not None
    assert "Synthetic reply" not in repr(claimed)
    delivery.clock.now += LEASE_TIME - timedelta(microseconds=1)
    assert (await delivery.runner.next(job.id)).phase == "inflight"
    delivery.clock.now += timedelta(microseconds=1)
    assert (await delivery.runner.next(job.id)).phase == "ambiguous"
    assert not await delivery.repository.known(job.id)
    delivery.bot.assert_not_awaited()
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.finish(claimed, "done", "late", message_id=10, not_before=NOW)


async def test_interrupted_send_reconciliation_does_not_depend_on_retaining_delivery_access(
    delivery,
):
    job = await enqueue(delivery)
    await delivery.repository.claim(job.id, now=NOW)
    delivery.clock.now += LEASE_TIME
    delivery.eligible.return_value = False
    result = await delivery.runner.next(job.id)
    assert result.phase == "ambiguous"
    assert result.outcome_code == "interrupted_send"
    delivery.bot.assert_not_awaited()


async def test_a_crashed_fixed_target_edit_is_retried_without_creating_a_new_message(delivery):
    request = EditMessageText(chat_id=42, message_id=10, text="Updated")
    job = await enqueue(delivery, [request])
    previous = await delivery.repository.claim(job.id, now=NOW)
    delivery.clock.now += LEASE_TIME
    result = await delivery.runner.next(job.id)
    assert result.phase == "done"
    assert (await step(delivery, job.id))[0]["attempts"] == 2
    assert delivery.bot.await_args.args[0].message_id == 10
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.finish(previous, "done", "late", message_id=10, not_before=NOW)


@pytest.mark.parametrize("error_type", [TelegramNetworkError, TelegramServerError])
async def test_network_and_server_errors_stop_new_sends_with_an_unknown_outcome(
    delivery, error_type
):
    request = SendMessage(chat_id=42, text="Synthetic")
    job = await enqueue(delivery, [request])
    delivery.bot.side_effect = error_type(request, "synthetic private diagnostic")
    result = await delivery.runner.next(job.id)
    assert result.phase == "ambiguous"
    assert result.outcome_code == "unknown_outcome"
    row = (await step(delivery, job.id))[0]
    assert row["outcome_code"] == "unknown_outcome"
    assert "private diagnostic" not in json.dumps(row)
    await delivery.runner.next(job.id)
    assert delivery.bot.await_count == 1


async def test_decode_error_is_an_unknown_send_outcome(delivery):
    job = await enqueue(delivery)
    delivery.bot.side_effect = ClientDecodeError("Synthetic response", ValueError("fixture"), {})
    assert (await delivery.runner.next(job.id)).phase == "ambiguous"


async def test_fixed_target_timeout_retries_only_after_backoff_and_stops_at_attempt_limit(delivery):
    request = EditMessageText(chat_id=42, message_id=10, text="Updated")
    job = await enqueue(delivery, [request])
    delivery.bot.side_effect = TimeoutError()
    for _ in range(MAX_ATTEMPTS):
        assert (await delivery.runner.next(job.id)).phase == "ready"
        count = delivery.bot.await_count
        await delivery.runner.next(job.id)
        assert delivery.bot.await_count == count
        delivery.clock.now += timedelta(seconds=1)
    assert (await delivery.runner.next(job.id)).phase == "failed"
    assert delivery.bot.await_count == MAX_ATTEMPTS


async def test_rate_limit_has_a_known_rejection_and_waits_until_telegram_retry_time(delivery):
    request = SendMessage(chat_id=42, text="Synthetic")
    job = await enqueue(delivery, [request])
    delivery.bot.side_effect = TelegramRetryAfter(request, "Synthetic", retry_after=20)
    assert (await delivery.runner.next(job.id)).phase == "ready"
    delivery.clock.now += timedelta(seconds=19)
    assert await delivery.repository.due(SCOPE, now=delivery.clock.now) == ()
    await delivery.runner.next(job.id)
    assert delivery.bot.await_count == 1
    delivery.clock.now += timedelta(seconds=1)
    delivery.bot.side_effect = None
    assert (await delivery.runner.next(job.id)).phase == "done"


@pytest.mark.parametrize("error_type", [TelegramBadRequest, TelegramForbiddenError])
async def test_explicit_api_rejection_stops_the_plan_without_marking_later_steps_done(
    delivery, error_type
):
    request = SendMessage(chat_id=42, text="Synthetic")
    job = await enqueue(delivery, [request, DeleteMessage(chat_id=42, message_id=5)])
    delivery.bot.side_effect = error_type(request, "Synthetic rejection")
    result = await delivery.runner.next(job.id)
    assert result.phase == "failed"
    assert result.completed_steps == 0
    assert not await delivery.repository.known(job.id)
    await delivery.runner.next(job.id)
    assert delivery.bot.await_count == 1


@pytest.mark.parametrize(
    "operation,reason",
    [
        (EditMessageText(chat_id=42, message_id=10, text="Updated"), "message is not modified"),
        (DeleteMessage(chat_id=42, message_id=10), "message to delete not found"),
    ],
)
async def test_repeated_fixed_target_confirmation_is_safe_after_a_lost_acknowledgement(
    delivery, operation, reason
):
    job = await enqueue(delivery, [operation])
    delivery.bot.side_effect = TelegramBadRequest(operation, reason)
    assert (await delivery.runner.next(job.id)).phase == "done"
    assert (await delivery.repository.known(job.id))[0].message_id == 10


async def test_delete_uses_the_known_target_and_does_not_invent_a_new_message(delivery):
    job = await enqueue(delivery, [DeleteMessage(chat_id=42, message_id=15)])
    delivery.bot.return_value = True
    assert (await delivery.runner.next(job.id)).phase == "done"
    assert (await delivery.repository.known(job.id))[0].message_id == 15


@pytest.mark.parametrize("response", [True, sent(0), sent(chat=43)])
async def test_a_malformed_or_foreign_send_result_is_not_confirmation(delivery, response):
    job = await enqueue(delivery)
    delivery.bot.return_value = response
    assert (await delivery.runner.next(job.id)).phase == "ambiguous"


async def test_an_edit_response_for_another_message_cannot_be_used_as_display_confirmation(
    delivery,
):
    job = await enqueue(delivery, [EditMessageText(chat_id=42, message_id=10, text="Updated")])
    delivery.bot.return_value = sent(11)
    assert (await delivery.runner.next(job.id)).phase == "ready"
    assert not await delivery.repository.known(job.id)


async def test_current_access_is_checked_before_claim_and_again_before_api_io(delivery):
    job = await enqueue(delivery)
    delivery.eligible.return_value = False
    assert (await delivery.runner.next(job.id)).phase == "ready"
    assert (await step(delivery, job.id))[0]["attempts"] == 0
    delivery.eligible.side_effect = [True, False]
    assert (await delivery.runner.next(job.id)).phase == "failed"
    delivery.bot.assert_not_awaited()


async def test_access_lookup_failure_before_io_does_not_turn_an_unsent_request_ambiguous(delivery):
    job = await enqueue(delivery)
    delivery.eligible.side_effect = [True, RuntimeError("Synthetic lookup failure")]
    with pytest.raises(RuntimeError):
        await delivery.runner.next(job.id)
    assert (await delivery.repository.get(job.id)).phase == "ready"
    assert (await step(delivery, job.id))[0]["attempts"] == 0
    delivery.bot.assert_not_awaited()


async def test_repeated_preflight_errors_never_exhaust_unused_telegram_attempts(delivery):
    job = await enqueue(delivery)
    for _ in range(MAX_ATTEMPTS + 2):
        delivery.eligible.side_effect = [True, RuntimeError("Synthetic lookup failure")]
        with pytest.raises(RuntimeError, match="Synthetic lookup failure"):
            await delivery.runner.next(job.id)
    assert (await step(delivery, job.id))[0]["attempts"] == 0
    delivery.bot.assert_not_awaited()
    delivery.eligible.side_effect = None
    assert (await delivery.runner.next(job.id)).phase == "done"
    assert (await step(delivery, job.id))[0]["attempts"] == 1


async def test_revoked_preflight_refunds_only_the_unused_claim(delivery):
    job = await enqueue(delivery)
    delivery.eligible.side_effect = [True, False]
    assert (await delivery.runner.next(job.id)).phase == "failed"
    assert (await step(delivery, job.id))[0]["attempts"] == 0
    delivery.bot.assert_not_awaited()


async def test_cancelled_preflight_releases_without_marking_an_unattempted_send_ambiguous(delivery):
    job = await enqueue(delivery)
    entered = asyncio.Event()
    count = 0

    async def check(_job):
        nonlocal count
        count += 1
        if count == 2:
            entered.set()
            await asyncio.Event().wait()
        return True

    delivery.eligible.side_effect = check
    task = asyncio.create_task(delivery.runner.next(job.id))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await delivery.repository.get(job.id)).phase == "ready"
    assert (await step(delivery, job.id))[0]["attempts"] == 0
    delivery.bot.assert_not_awaited()


async def test_preflight_refund_cannot_overwrite_a_recovered_or_completed_claim(delivery):
    job = await enqueue(delivery)
    old = await delivery.repository.claim(job.id, now=NOW)
    await delivery.repository.recover(job.id, now=NOW + LEASE_TIME)
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.release_before_send(old, revoked=False, now=NOW)
    assert (await delivery.repository.get(job.id)).phase == "ambiguous"
    other = await enqueue(delivery, reference="another")
    claim = await delivery.repository.claim(other.id, now=NOW)
    await delivery.repository.finish(claim, "done", "confirmed", message_id=10, not_before=NOW)
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.release_before_send(claim, revoked=True, now=NOW)
    assert (await delivery.repository.get(other.id)).phase == "done"


async def test_preflight_refund_preserves_an_earlier_known_rate_limit_attempt(delivery):
    job = await enqueue(delivery)
    retry = TelegramRetryAfter(
        method=SendMessage(chat_id=42, text="Example"),
        retry_after=10,
        message="Synthetic rate limit",
    )
    delivery.bot.side_effect = retry
    await delivery.runner.next(job.id)
    delivery.clock.now += timedelta(seconds=10)
    delivery.eligible.side_effect = [True, RuntimeError("Synthetic lookup failure")]
    with pytest.raises(RuntimeError, match="Synthetic lookup failure"):
        await delivery.runner.next(job.id)
    assert (await step(delivery, job.id))[0]["attempts"] == 1
    assert delivery.bot.await_count == 1


@pytest.mark.parametrize("recovered", [False, True])
async def test_expired_or_recovered_lease_cannot_enter_api_after_slow_preflight(
    delivery, recovered
):
    job = await enqueue(delivery)
    checks = 0

    async def slow(_job):
        nonlocal checks
        checks += 1
        if checks == 2:
            delivery.clock.now += LEASE_TIME
            if recovered:
                await delivery.repository.recover(job.id, now=delivery.clock.now)
        return True

    delivery.eligible.side_effect = slow
    result = await delivery.runner.next(job.id)
    assert result.phase == ("ambiguous" if recovered else "ready")
    assert (await step(delivery, job.id))[0]["attempts"] == int(recovered)
    delivery.bot.assert_not_awaited()


async def test_task_cancellation_during_a_new_send_retains_ambiguity_and_originals(delivery):
    job = await enqueue(delivery)
    started = asyncio.Event()

    async def wait(method):
        started.set()
        await asyncio.Event().wait()

    delivery.bot.side_effect = wait
    task = asyncio.create_task(delivery.runner.next(job.id))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert (await delivery.repository.get(job.id)).phase == "ambiguous"


async def test_unexpected_error_after_api_entry_is_visible_and_records_unknown_outcome(delivery):
    job = await enqueue(delivery)
    delivery.bot.side_effect = RuntimeError("Synthetic transport defect")
    with pytest.raises(RuntimeError):
        await delivery.runner.next(job.id)
    assert (await delivery.repository.get(job.id)).phase == "ambiguous"


async def test_result_persistence_failure_cannot_cause_a_confirmed_new_send_to_repeat(
    delivery, monkeypatch
):
    job = await enqueue(delivery)
    original = delivery.repository.finish
    monkeypatch.setattr(
        delivery.repository, "finish", AsyncMock(side_effect=RuntimeError("Fixture"))
    )
    with pytest.raises(RuntimeError):
        await delivery.runner.next(job.id)
    assert delivery.bot.await_count == 1
    monkeypatch.setattr(delivery.repository, "finish", original)
    delivery.clock.now += LEASE_TIME
    assert (await delivery.runner.next(job.id)).phase == "ambiguous"
    assert delivery.bot.await_count == 1


async def test_due_work_is_scope_bounded_and_excludes_blocked_suffixes_and_active_leases(delivery):
    first = await enqueue(delivery)
    other = await enqueue(delivery, reference="other", scope="other.scope")
    assert await delivery.repository.due(SCOPE, now=NOW) == (first.id,)
    await delivery.repository.claim(first.id, now=NOW)
    assert await delivery.repository.due(SCOPE, now=NOW) == ()
    assert await delivery.repository.due(SCOPE, now=NOW + LEASE_TIME) == (first.id,)
    assert await delivery.repository.due("other.scope", now=NOW) == (other.id,)
    assert await delivery.repository.due("unknown", now=NOW) == ()


@pytest.mark.parametrize("limit", [True, 0, 129])
async def test_due_work_batch_is_strictly_bounded(delivery, limit):
    with pytest.raises(ValueError):
        await delivery.repository.due(SCOPE, now=NOW, limit=limit)


@pytest.mark.parametrize(
    "method",
    [
        SendMessage(chat_id=43, text="Wrong recipient"),
        SendMessage(chat_id=42, text="Paid", allow_paid_broadcast=True),
        SendMessage(chat_id=42, text="Business", business_connection_id="fixture-business"),
        SendMessage(chat_id=42, text="Topic", message_thread_id=1),
        SendPhoto(chat_id=42, photo="https://example.test/fixture.png"),
        SendPhoto(chat_id=42, photo=BufferedInputFile(b"fixture", filename="fixture.png")),
        EditMessageText(chat_id=42, inline_message_id="inline", text="Invalid"),
    ],
)
def test_persistent_plans_reject_foreign_targets_urls_uploads_and_unrelated_telegram_modes(method):
    with pytest.raises(ValueError):
        freeze(method, 42)


def test_native_media_references_round_trip_without_download_or_reupload():
    request = SendRichMessage(
        chat_id=42,
        rich_message=InputRichMessage(
            blocks=[InputRichBlockPhoto(photo=InputMediaPhoto(media="synthetic-photo"))]
        ),
    )
    name, encoded = freeze(request, 42)
    restored = thaw(name, encoded, 42)
    assert restored.rich_message.blocks[0].photo.media == "synthetic-photo"
    assert restored.disable_notification is None
    assert json.loads(encoded)["protect_content"] is None


@pytest.mark.parametrize(
    "name,encoded", [("unknown", "{}"), ("sendMessage", "[]"), ("sendMessage", "bad-json")]
)
def test_unknown_or_malformed_stored_request_rejects_without_exposing_its_contents(name, encoded):
    with pytest.raises(ValueError, match="Unsupported private"):
        thaw(name, encoded, 42)


def test_missing_fixed_target_identity_is_not_inferred():
    name, encoded = freeze(SendMessage(chat_id=42, text="Synthetic"), 42)
    with pytest.raises(ValueError):
        fixed_message_id(name, encoded, 42)


async def test_corrupted_request_fails_before_network_io(delivery):
    job = await enqueue(delivery)
    async with delivery.database.transaction() as connection:
        await connection.execute(
            "UPDATE telegram_delivery_steps SET request_json='{}' WHERE job_id=?", (job.id,)
        )
    assert (await delivery.runner.next(job.id)).phase == "failed"
    delivery.bot.assert_not_awaited()


@pytest.mark.parametrize("phase,message_id", [("inflight", None), ("done", None), ("failed", 10)])
async def test_completion_requires_a_matching_result_phase(delivery, phase, message_id):
    job = await enqueue(delivery)
    claim = await delivery.repository.claim(job.id, now=NOW)
    with pytest.raises(ValueError):
        await delivery.repository.finish(
            claim, phase, "fixture", message_id=message_id, not_before=NOW
        )


async def test_missing_job_never_creates_work_or_returns_an_empty_success(delivery):
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.get("missing")
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.known("missing")


async def test_schema10_upgrade_leaves_existing_support_data_intact(tmp_path):
    database = Database(tmp_path / "upgrade.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:10]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
        await connection.execute(
            "INSERT INTO content(key,text) VALUES('fixture.preserved','Synthetic content')"
        )
    await migrate(database)
    repository = DeliveryRepository(database)
    assert await repository.due(SCOPE, now=NOW) == ()
    async with (
        database.connect() as connection,
        connection.execute("SELECT text FROM content WHERE key='fixture.preserved'") as cursor,
    ):
        assert (await cursor.fetchone())[0] == "Synthetic content"
