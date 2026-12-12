"""Known send and control receipts precede replacement of another notice."""

from datetime import timedelta

import pytest

from sui_bot.content.models import RichText
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.support.models import Actor, Payload
from sui_bot.telegram.support.notices.models import NoticeUnavailable
from sui_bot.telegram.support.notices.repository import NoticeRepository
from sui_bot.telegram.support.notices.transitions import NoticeTransitions
from tests.test_support_notice_resolution import prepare, scalar
from tests.test_support_publication import NOW
from tests.test_support_publication import publication as publication


async def queued(backend, *, another=False):
    if another:
        count = await scalar(backend.database, "SELECT COUNT(*) FROM support_messages")
        await backend.support.reply(
            Actor(100),
            backend.receipt.ticket_id,
            Payload(RichText("Another public message")),
            source_key=f"public-{count}",
            now=NOW,
        )
    repo = NoticeRepository(backend.database)
    (intent,) = await repo.unresolved()
    plan = await prepare(backend, intent)
    (row,) = await repo.resolve(intent, (plan,), now=NOW)
    return row


async def activate(backend, row):
    transitions = NoticeTransitions(backend.database)
    await backend.runner.next(row.send_job)
    row = await transitions.controls(row.id, now=NOW)
    await backend.runner.next(row.controls_job)
    return await transitions.activate(row.id, now=NOW)


async def test_controls_require_known_send_and_current_requires_confirmed_controls(publication):
    row = await queued(publication)
    transitions = NoticeTransitions(publication.database)
    with pytest.raises(NoticeUnavailable):
        await transitions.controls(row.id, now=NOW)
    assert (await transitions.activate(row.id, now=NOW)).phase == "queued"
    await publication.runner.next(row.send_job)
    known = await publication.delivery.known(row.send_job)
    row = await transitions.controls(row.id, now=NOW)
    assert row.message_id == known[0].message_id
    assert row.phase == "controls"
    assert await transitions.controls(row.id, now=NOW) == row
    with pytest.raises(NoticeUnavailable):
        await transitions.activate(row.id, now=NOW)
    await publication.runner.next(row.controls_job)
    row = await transitions.activate(row.id, now=NOW)
    assert row.phase == "current"
    assert await transitions.activate(row.id, now=NOW) == row


async def test_new_controls_are_confirmed_before_old_notice_retirement_or_cleanup(publication):
    old = await activate(publication, await queued(publication))
    transitions, repo = (
        NoticeTransitions(publication.database),
        NoticeRepository(publication.database),
    )
    new = await queued(publication, another=True)
    assert (await repo.get(old.id)).phase == "current"
    await publication.runner.next(new.send_job)
    new = await transitions.controls(new.id, now=NOW)
    assert (await repo.get(old.id)).cleanup_job is None
    await publication.runner.next(new.controls_job)
    await transitions.activate(new.id, now=NOW)
    old = await repo.get(old.id)
    assert old.phase == "superseded"
    assert old.cleanup_job is not None
    assert (await repo.get(new.id)).phase == "current"
    with pytest.raises(NavigationUnavailable):
        await publication.navigation.origin(old.token, 900, 900, now=NOW, administrator=True)
    assert (await publication.delivery.get(old.cleanup_job)).total_steps == 2
    assert not any(
        call.args[0].__api_method__ == "deleteMessage" for call in publication.bot.await_args_list
    )


async def test_a_notice_already_converted_to_another_view_is_never_deleted_as_old_notice(
    publication,
):
    old = await activate(publication, await queued(publication))
    replacement = await publication.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await publication.navigation.bind(replacement.token, 900, 900, old.message_id, now=NOW)
    await activate(publication, await queued(publication, another=True))
    old = await NoticeRepository(publication.database).get(old.id)
    assert old.phase == "opened"
    assert old.cleanup_job is None


async def test_a_delayed_older_notice_cannot_displace_a_newer_confirmed_notice(publication):
    first = await queued(publication)
    newer = await activate(publication, await queued(publication, another=True))
    older = await activate(publication, first)
    assert older.phase == "superseded"
    assert older.cleanup_job is not None
    assert (await NoticeRepository(publication.database).get(newer.id)).phase == "current"


async def test_unknown_new_send_keeps_old_notice_and_retains_ambiguity_after_access_loss(
    publication,
):
    old = await activate(publication, await queued(publication))
    row = await queued(publication, another=True)
    publication.bot.side_effect = TimeoutError()
    await publication.runner.next(row.send_job)
    stopped = await NoticeTransitions(publication.database).terminal(row.id, now=NOW, denied=True)
    assert stopped.phase == "ambiguous"
    assert (await NoticeRepository(publication.database).get(old.id)).phase == "current"
    assert (await NoticeRepository(publication.database).get(old.id)).cleanup_job is None


async def test_a_live_send_lease_is_not_falsely_finalized_when_access_is_lost(publication):
    row = await queued(publication)
    transitions = NoticeTransitions(publication.database)
    claim = await publication.delivery.claim(row.send_job, now=NOW)
    assert claim is not None
    assert (await transitions.terminal(row.id, now=NOW, denied=True)).phase == "queued"
    later = NOW + timedelta(minutes=3)
    assert (await transitions.terminal(row.id, now=later, denied=True)).phase == "ambiguous"


async def test_unattempted_work_is_stopped_only_after_explicit_access_denial(publication):
    row = await queued(publication)
    transitions = NoticeTransitions(publication.database)
    with pytest.raises(NoticeUnavailable):
        await transitions.terminal(row.id, now=NOW)
    stopped = await transitions.terminal(row.id, now=NOW, denied=True)
    assert stopped.phase == "stopped"
    assert (await publication.delivery.get(row.send_job)).phase == "failed"
    assert await transitions.terminal(row.id, now=NOW, denied=True) == stopped


async def test_superseded_binding_cannot_be_activated_even_with_a_confirmed_markup_job(publication):
    row = await queued(publication)
    transitions = NoticeTransitions(publication.database)
    await publication.runner.next(row.send_job)
    row = await transitions.controls(row.id, now=NOW)
    await publication.runner.next(row.controls_job)
    replacement = await publication.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await publication.navigation.bind(replacement.token, 900, 900, row.message_id, now=NOW)
    with pytest.raises(NoticeUnavailable):
        await transitions.activate(row.id, now=NOW)
