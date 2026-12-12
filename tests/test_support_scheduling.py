"""Deferred old work cannot occupy a whole recovery batch or bypass ordered steps."""

from datetime import timedelta

from aiogram.methods import SendMessage

from sui_bot.content.models import RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ViewState
from sui_bot.support.forms.interaction import SupportInputs
from sui_bot.support.forms.models import FormKind
from sui_bot.support.forms.store import FEATURE, cancel_context
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.forms.presenter import SenderPresenter
from sui_bot.telegram.support.forms.source import FormSource
from sui_bot.telegram.support.params import ADMIN_DIRECTORY, DirectoryParams, HistoryParams
from sui_bot.telegram.support.publication import artifacts
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application
from tests.test_support_publisher import media_ticket


async def pause(application, job_id, until):
    from sui_bot.storage.timestamps import to_timestamp

    async with application.backend.database.transaction() as connection:
        await connection.execute(
            "UPDATE telegram_delivery_steps SET not_before=? WHERE job_id=? AND phase='ready'",
            (to_timestamp(until), job_id),
        )


async def pending_publication(application, message_id, *, actor=ADMIN):
    application.backend.bot.side_effect = TimeoutError()
    return await application.publisher.show(
        actor,
        HistoryParams(ticket_id=application.backend.receipt.ticket_id),
        message_id,
    )


async def test_more_than_one_batch_of_deferred_publications_cannot_starve_a_ready_owner(
    application,
):
    old = []
    for index in range(33):
        row = await pending_publication(application, 1000 + index)
        await pause(application, row.primary_job, NOW + timedelta(days=1))
        old.append(row)
    fresh = await pending_publication(application, 2000, actor=Actor(100))
    await pause(application, fresh.primary_job, NOW)
    pending = await application.publisher.repository.pending(now=NOW, limit=1)
    assert [row.token for row in pending] == [fresh.token]
    application.backend.bot.side_effect = application.backend.transport
    application.backend.bot.reset_mock()
    assert await application.publisher.tick()
    assert (await application.publisher.repository.get(fresh.token)).phase == "complete"
    assert application.backend.bot.await_count == 2
    for row in old:
        assert (await application.publisher.repository.get(row.token)).phase == "primary"


async def test_a_ready_later_step_cannot_bypass_the_deferred_first_step(application):
    row = await pending_publication(application, 10)
    async with application.backend.database.transaction() as connection:
        from sui_bot.storage.timestamps import to_timestamp

        await connection.execute(
            "UPDATE telegram_delivery_steps SET not_before=? WHERE job_id=? AND ordinal=0",
            (to_timestamp(NOW + timedelta(days=1)), row.primary_job),
        )
    assert await application.publisher.repository.pending(now=NOW) == ()
    assert row.primary_job not in await application.publisher.delivery.due(
        "support.presentation", now=NOW
    )


async def test_a_finished_job_is_selected_to_commit_its_feature_display_receipt(application):
    row = await pending_publication(application, 10)
    await pause(application, row.primary_job, NOW)
    application.backend.bot.side_effect = application.backend.transport
    await application.backend.runner.next(row.primary_job)
    await application.backend.runner.next(row.primary_job)
    assert (await application.publisher.delivery.get(row.primary_job)).phase == "done"
    assert await application.backend.support.unseen(ADMIN, row.ticket_id) == 1
    assert [item.token for item in await application.publisher.repository.pending(now=NOW)] == [
        row.token
    ]
    assert await application.publisher.tick()
    assert await application.backend.support.unseen(ADMIN, row.ticket_id) == 0


async def test_a_live_lease_waits_until_its_deadline_then_recovers(application):
    row = await pending_publication(application, 10)
    await pause(application, row.primary_job, NOW)
    claim = await application.publisher.delivery.claim(row.primary_job, now=NOW)
    assert claim is not None
    assert await application.publisher.repository.pending(now=NOW) == ()
    application.clock.now = NOW + timedelta(minutes=3)
    assert [
        item.token
        for item in await application.publisher.repository.pending(now=application.clock.now)
    ] == [row.token]
    application.backend.bot.side_effect = application.backend.transport
    assert await application.publisher.tick()
    assert (await application.publisher.repository.get(row.token)).phase == "complete"


async def test_expired_unknown_send_is_reconciled_even_after_administrative_access_was_revoked(
    application,
):
    receipt = await media_ticket(application)
    row = await application.publisher.show(ADMIN, HistoryParams(ticket_id=receipt.ticket_id), 10)
    assert row.phase == "fallback"
    claim = await application.publisher.delivery.claim(row.fallback_job, now=NOW)
    assert claim is not None
    application.clock.now = NOW + timedelta(minutes=3)
    application.administrators.clear()
    before = application.backend.bot.await_count
    assert await application.publisher.tick()
    assert (await application.publisher.repository.get(row.token)).phase == "abandoned"
    assert (await application.publisher.delivery.get(row.fallback_job)).phase == "ambiguous"
    later = [
        call.args[0].__api_method__ for call in application.backend.bot.await_args_list[before:]
    ]
    assert all(name == "deleteMessage" for name in later)


async def test_deferred_ui_cleanup_cannot_hide_a_later_runnable_artifact(application):
    row = await application.publisher.show(
        ADMIN, HistoryParams(ticket_id=application.backend.receipt.ticket_id), 10
    )
    identifiers = []
    for index in range(34):
        message = await application.backend.transport(SendMessage(chat_id=900, text="Synthetic UI"))
        identifiers.append(message.message_id)
        async with application.backend.database.transaction() as connection:
            await artifacts.register(connection, 900, message.message_id, row.token)
            await artifacts.schedule(
                connection,
                900,
                message.message_id,
                row.token,
                NOW + (timedelta(days=1) if index < 33 else timedelta()),
            )
    pending = await application.publisher.artifacts.pending(now=NOW)
    assert [item.message_id for item in pending] == [identifiers[-1]]
    application.backend.bot.reset_mock()
    assert await application.publisher.clean_artifacts()
    deleted = [call.args[0].message_id for call in application.backend.bot.await_args_list]
    assert deleted == [identifiers[-1]]


async def test_deferred_sender_intents_cannot_starve_an_unselected_saved_reply(application):
    backend = application.backend
    coordinator = InputCoordinator(backend.database)
    coordinator.register(FEATURE, cancel_context)
    forms = SupportInputs(coordinator)
    for index in range(34):
        now = NOW + timedelta(microseconds=index)
        application.clock.now = now
        origin = await backend.navigation.create(
            900,
            900,
            ViewState(route=ADMIN_DIRECTORY, params=DirectoryParams().model_dump(mode="json")),
            now=now,
            requires_admin=True,
            administrator=True,
        )
        message_id = 1000 + index * 10
        await backend.navigation.bind(
            origin.token, 900, 900, message_id, now=now, administrator=True
        )
        form = await forms.begin(
            ADMIN,
            FormKind.REPLY,
            ticket_id=backend.receipt.ticket_id,
            origin_token=origin.token,
            after_message_id=message_id,
            update_id=index * 2 + 1,
            now=now,
        )
        context = await coordinator.current(900, now=now)
        await forms.capture(
            context,
            ADMIN,
            index * 2 + 2,
            message_id + 1,
            lambda: Payload(RichText("Synthetic saved reply")),
            now=now,
        )
        if index < 33:
            backend.bot.side_effect = TimeoutError()
            row = await application.publisher.show(
                ADMIN,
                HistoryParams(ticket_id=backend.receipt.ticket_id),
                message_id,
                source=FormSource(form.id),
            )
            await pause(application, row.primary_job, NOW + timedelta(days=1))
    sender = SenderPresenter(
        application.publisher,
        application.allowed.__contains__,
        application.administrators.__contains__,
        lambda: application.clock.now,
    )
    pending = await sender.intents.pending(now=application.clock.now, limit=1)
    assert [item.form_id for item in pending] == [form.id]
    backend.bot.side_effect = backend.transport
    assert await sender.tick()
    assert await sender.intents.pending(now=application.clock.now) == ()
