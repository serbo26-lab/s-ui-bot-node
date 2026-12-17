"""The real dispatcher uses Telegram update ordering and one shared input owner."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from aiogram.types import Chat, Message, PhotoSize, Update

from sui_bot.faq.editing.interaction import FEATURE, FaqInputs, cancel_context
from sui_bot.faq.editing.models import EditPhase
from sui_bot.interaction.models import InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.callbacks import callback_data
from sui_bot.prototype.composition import compose
from sui_bot.telegram.serialization import ActorIntake
from tests.support.telegram_app import NOW, OWNER


def coordinator(admin):
    result = InputCoordinator(admin.database)
    result.register(FEATURE, cancel_context)
    return result


def message(value, *, message_id=10_000):
    return Message(
        message_id=message_id,
        date=NOW,
        chat=Chat(id=1, type="private"),
        from_user=OWNER,
        text=value,
    )


async def delayed_text(admin, update_id, value):
    await admin.dispatcher.feed_update(
        admin.bot, Update(update_id=update_id, message=message(value))
    )


async def test_old_queued_message_with_a_higher_message_id_cannot_answer_a_new_prompt(admin):
    await admin.manage()
    queued_id = admin.updates
    await admin.click("body")
    before = await admin.edits.active(1, now=NOW)
    await delayed_text(admin, queued_id, "Old queued text")
    assert await admin.edits.active(1, now=NOW) == before
    await admin.text("Current answer")
    assert (await admin.edits.active(1, now=NOW)).body.text == "Current answer"


async def test_a_repeated_prompt_resets_the_boundary_to_its_callback_update(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("First preview")
    old_id = admin.updates
    await admin.click("body")
    await delayed_text(admin, old_id, "Queued before second prompt")
    draft = await admin.edits.active(1, now=NOW)
    assert draft.body.text == "First preview"
    assert draft.phase == EditPhase.INPUT
    await admin.text("Second preview")
    assert (await admin.edits.active(1, now=NOW)).body.text == "Second preview"


async def test_an_old_queued_command_does_not_cancel_newer_input(admin):
    await admin.manage()
    old_id = admin.updates
    await admin.click("body")
    before = await admin.edits.active(1, now=NOW)
    calls = len(admin.session.calls)
    await delayed_text(admin, old_id, "/admin")
    assert len(admin.session.calls) == calls
    assert await admin.edits.active(1, now=NOW) == before
    await admin.text("After old command")
    assert (await admin.edits.active(1, now=NOW)).phase == EditPhase.PREVIEW


async def test_invalid_input_advances_ordering_without_losing_the_prompt(admin):
    await admin.manage()
    await admin.click("add_page")
    await admin.text("\n")
    invalid_id = admin.updates
    before = await admin.edits.active(1, now=NOW)
    assert before.phase == EditPhase.INPUT
    await delayed_text(admin, invalid_id - 1, "Older valid title")
    assert await admin.edits.active(1, now=NOW) == before
    await admin.text("Valid title")
    assert (await admin.edits.active(1, now=NOW)).title == "Valid title"


async def test_non_text_input_is_rejected_without_cancelling_the_draft(admin):
    await admin.manage()
    await admin.click("body")
    await admin.feed(
        message=Message(
            message_id=500,
            date=NOW,
            chat=Chat(id=1, type="private"),
            from_user=OWNER,
            photo=[PhotoSize(file_id="test-photo", file_unique_id="test", width=100, height=100)],
        )
    )
    assert (await admin.edits.active(1, now=NOW)).phase == EditPhase.INPUT
    await admin.text("Text after photo")
    assert (await admin.edits.active(1, now=NOW)).body.text == "Text after photo"


async def test_restart_retains_the_exact_context_and_input_update_boundary(admin):
    await admin.manage()
    await admin.click("body")
    inputs = coordinator(admin)
    before = await inputs.current(1, now=NOW)
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    assert await inputs.current(1, now=NOW) == before
    await delayed_text(admin, admin.updates - 1, "Before restart and prompt")
    await admin.text("After restart")
    current = await inputs.current(1, now=NOW)
    assert current.id == before.id
    assert not current.awaiting
    assert current.after_update_id == admin.updates


async def test_current_main_menu_cancels_both_domain_and_shared_preview(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("Unpublished preview")
    inputs = coordinator(admin)
    assert not (await inputs.current(1, now=NOW)).awaiting
    await admin.text("❓ FAQ")
    assert await inputs.current(1, now=NOW) is None
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == ""


async def test_save_finishes_input_with_the_same_publication_transaction(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("Published")
    await admin.click("save")
    assert await coordinator(admin).current(1, now=NOW) is None
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == "Published"


async def test_failed_publication_keeps_input_and_content_unchanged(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("Draft")
    inputs = coordinator(admin)
    before = await inputs.current(1, now=NOW)
    await admin.faq.set_root((await admin.faq.get(0)).body, expected_revision=1, now=NOW)
    await admin.click("save")
    assert await inputs.current(1, now=NOW) == before
    assert (await admin.edits.active(1, now=NOW)).body.text == "Draft"
    assert (await admin.faq.get(0)).body.text == ""


async def test_old_faq_close_does_not_cancel_a_different_feature(admin):
    await admin.manage()
    await admin.click("body")
    old_view = await admin.view()
    inputs = coordinator(admin)

    async def cancel_other(connection, context):
        pass

    inputs.register("support.reply", cancel_other)

    async def build(connection):
        return Target(
            "synthetic-ticket-reference", True, datetime.now(UTC) + timedelta(hours=1), None
        )

    next_id = admin.updates + 1
    current, _ = await inputs.begin(1, "support.reply", next_id, build, now=datetime.now(UTC))
    admin.updates = next_id
    await admin.click("close", data=callback_data(old_view.token, "close"))
    assert await inputs.current(1, now=NOW) == current
    assert await admin.edits.active(1, now=NOW) is None


async def test_routing_snapshot_cannot_capture_into_a_replacement_draft(admin):
    await admin.manage()
    await admin.click("body")
    inputs = coordinator(admin)
    old = await inputs.current(1, now=NOW)
    await admin.text("/admin")
    await admin.click("interface")
    await admin.click("faq")
    await admin.click("body")
    current = await inputs.current(1, now=NOW)
    edits = FaqInputs(inputs)

    def read():
        raise AssertionError("A stale routing snapshot must not read the message")

    with pytest.raises(InputUnavailable):
        await edits.capture(old, admin.updates + 1, 10_000, read, now=NOW)
    assert await inputs.current(1, now=NOW) == current
    assert (await admin.edits.active(1, now=NOW)).phase == EditPhase.INPUT


async def test_immediate_answer_waits_for_the_prompt_before_input_filters_run(admin, monkeypatch):
    await admin.manage()
    started, release, message_intake = asyncio.Event(), asyncio.Event(), asyncio.Event()
    original_begin, original_intake = FaqInputs.begin, ActorIntake.__call__

    async def slow_begin(self, *args, **kwargs):
        started.set()
        await release.wait()
        return await original_begin(self, *args, **kwargs)

    async def observed_intake(self, handler, event, data):
        if isinstance(event, Message) and event.text == "Immediate answer":
            message_intake.set()
        return await original_intake(self, handler, event, data)

    monkeypatch.setattr(FaqInputs, "begin", slow_begin)
    monkeypatch.setattr(ActorIntake, "__call__", observed_intake)
    prompt = asyncio.create_task(admin.click("body"))
    await started.wait()
    answer = asyncio.create_task(admin.text("Immediate answer"))
    await message_intake.wait()
    release.set()
    await asyncio.gather(prompt, answer)
    draft = await admin.edits.active(1, now=NOW)
    assert draft.phase == EditPhase.PREVIEW
    assert draft.body.text == "Immediate answer"
