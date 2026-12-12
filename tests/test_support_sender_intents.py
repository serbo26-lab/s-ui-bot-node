"""Saved support input selects one recoverable presentation without replaying a send."""

import asyncio
import sqlite3
from datetime import timedelta

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.support.forms.interaction import SupportInputs
from sui_bot.support.forms.models import FormKind
from sui_bot.support.forms.store import FEATURE, cancel_context
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.forms.intents import SenderIntents
from sui_bot.telegram.support.forms.presenter import SenderPresenter
from sui_bot.telegram.support.params import HistoryParams
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application


async def form(application, *, body=None, save=True):
    backend = application.backend
    coordinator = InputCoordinator(backend.database)
    coordinator.register(FEATURE, cancel_context)
    forms = SupportInputs(coordinator)
    origin = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(origin.token, 900, 900, 10, now=NOW)
    value = await forms.begin(
        ADMIN,
        FormKind.REPLY,
        ticket_id=backend.receipt.ticket_id,
        origin_token=origin.token,
        after_message_id=10,
        update_id=1,
        now=NOW,
    )
    if save:
        context = await coordinator.current(900, now=NOW)
        saved = await forms.capture(
            context,
            ADMIN,
            2,
            11,
            lambda: Payload(body or RichText("Saved public reply")),
            now=NOW,
        )
        return saved.form
    return value


async def show(application, value, *, actor=ADMIN, before=None):
    return await application.publisher.show(
        actor,
        HistoryParams(ticket_id=value.ticket_id, before=before),
        10,
        source_form_id=value.id,
    )


async def scalar(database, query):
    async with database.connect() as connection, connection.execute(query) as cursor:
        return (await cursor.fetchone())[0]


async def test_saved_form_links_completion_to_the_exact_confirmed_publication(application):
    value = await form(application)
    intents = SenderIntents(application.backend.database)
    assert len(await intents.pending()) == 1
    row = await show(application, value)
    assert row.phase == "complete"
    assert await intents.pending() == ()
    async with (
        application.backend.database.connect() as connection,
        connection.execute(
            "SELECT publication_token,completed_at FROM support_presentation_intents "
            "WHERE form_id=?",
            (value.id,),
        ) as cursor,
    ):
        selected = await cursor.fetchone()
    assert selected[0] == row.token
    assert selected[1] is not None


async def test_parallel_replay_reuses_the_selected_plan_and_never_resends_known_content(
    application,
):
    value = await form(application)
    first, second = await asyncio.gather(show(application, value), show(application, value))
    assert first.token == second.token
    assert application.backend.bot.await_count == 2
    assert (
        await scalar(application.backend.database, "SELECT COUNT(*) FROM support_presentations")
        == 1
    )


async def test_unknown_fallback_send_remains_ambiguous_across_sender_replay(application):
    value = await form(application, body=RichText("#reply", (Entity("hashtag", 0, 6),)))
    backend = application.backend

    async def lost(method):
        if method.__api_method__ == "sendMessage":
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = lost
    first = await show(application, value)
    assert first.phase == "ambiguous"
    replay = await show(application, value)
    assert replay.token == first.token
    assert replay.phase == "ambiguous"
    sends = [
        call for call in backend.bot.await_args_list if call.args[0].__api_method__ == "sendMessage"
    ]
    assert len(sends) == 1
    assert await SenderIntents(backend.database).pending() == ()


async def test_failed_intent_link_rolls_back_both_delivery_plans_and_the_publication(application):
    value = await form(application)
    database = application.backend.database
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_sender_link BEFORE UPDATE OF publication_token "
            "ON support_presentation_intents BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        await show(application, value)
    assert await scalar(database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0
    assert await scalar(database, "SELECT COUNT(*) FROM support_presentations") == 0
    assert (await SenderIntents(database).pending())[0].publication_token is None
    application.backend.bot.assert_not_awaited()


async def test_an_unsaved_form_cannot_authorize_history_delivery(application):
    value = await form(application, save=False)
    with pytest.raises(NavigationUnavailable):
        await show(application, value)
    application.backend.bot.assert_not_awaited()


async def test_history_page_must_actually_include_the_saved_message(application):
    value = await form(application)
    with pytest.raises(NavigationUnavailable):
        await show(application, value, before=value.result_message_id)
    assert (await SenderIntents(application.backend.database).pending())[
        0
    ].publication_token is None
    application.backend.bot.assert_not_awaited()


async def test_a_different_actor_cannot_claim_another_senders_form(application):
    value = await form(application)
    with pytest.raises(NavigationUnavailable):
        await show(application, value, actor=Actor(100))
    application.backend.bot.assert_not_awaited()


async def test_stopped_intent_is_not_reactivated_by_a_later_manual_replay(application):
    value = await form(application)
    intents = SenderIntents(application.backend.database)
    await intents.stop(value.id, "origin_unavailable")
    assert await intents.pending() == ()
    with pytest.raises(NavigationUnavailable):
        await show(application, value)
    application.backend.bot.assert_not_awaited()


async def test_newer_source_binding_rejects_sender_selection_and_rolls_back_its_plans(application):
    value = await form(application)
    backend = application.backend
    replacement = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(replacement.token, 900, 900, 10, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await show(application, value)
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 0
    assert await scalar(backend.database, "SELECT COUNT(*) FROM telegram_delivery_jobs") == 0
    assert (await SenderIntents(backend.database).pending())[0].publication_token is None
    backend.bot.assert_not_awaited()


async def test_sender_recovery_resumes_the_selected_plan_after_a_fixed_target_timeout(application):
    value = await form(application)
    backend = application.backend
    backend.bot.side_effect = TimeoutError()
    row = await show(application, value)
    assert row.phase == "primary"
    application.clock.now += timedelta(seconds=1)
    backend.bot.side_effect = backend.transport
    restarted = application.build()
    sender = SenderPresenter(
        restarted,
        application.allowed.__contains__,
        application.administrators.__contains__,
        lambda: application.clock.now,
    )
    assert await sender.tick()
    assert (await restarted.repository.get(row.token)).phase == "complete"
    assert await sender.intents.pending() == ()
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_presentations") == 1


async def test_revoked_sender_keeps_accepted_message_and_stops_unselected_presentation(application):
    value = await form(application)
    application.administrators.clear()
    sender = SenderPresenter(
        application.publisher,
        application.allowed.__contains__,
        application.administrators.__contains__,
        lambda: NOW,
    )
    assert await sender.tick()
    assert await sender.intents.pending() == ()
    history = await application.backend.support.history(ADMIN, value.ticket_id)
    assert history[-1].body.text == "Saved public reply"
    application.backend.bot.assert_not_awaited()
