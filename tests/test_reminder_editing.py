"""Confirmed shared schedules preserve neighbors, receipts and transaction ownership."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.interaction import repository as input_repository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.reminders.editing import ReminderPolicyEdits
from sui_bot.reminders.fields import Field, Selection, Unit, decode_policy, encode_policy
from sui_bot.reminders.form_store import FEATURE, cancel_context
from sui_bot.reminders.models import PRE_EXPIRY, Policy, Stage
from sui_bot.reminders.settings import SettingsConflict, SettingsUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "reminder-edits.sqlite")
    await migrate(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    return ReminderPolicyEdits(inputs, lambda actor: actor in {100, 200})


async def preview(editor, selection, text=None, *, actor=100, start=1):
    origin = await source(editor.inputs.database, actor, route="admin.reminders.settings")
    form = await editor.begin(origin, selection, (await editor.current()).revision, start, now=NOW)
    if not selection.toggle:
        context = await editor.inputs.current(actor, now=NOW)
        accepted = await editor.capture(context, text, start + 1, now=NOW)
        assert not accepted.invalid
        form = accepted.form
    return form


@pytest.mark.parametrize(
    "selection,text",
    [
        (Selection(Field.PAID), None),
        (Selection(Field.TRIAL), None),
        *((Selection(Field.ENABLED, stage), None) for stage in PRE_EXPIRY),
        (Selection(Field.INTERVAL, Stage.FIRST, Unit.DAYS), "4"),
        (Selection(Field.INTERVAL, Stage.FOURTH, Unit.HOURS), "6"),
    ],
)
async def test_confirm_restart_replay_updates_only_the_selected_value(editor, selection, text):
    before = await editor.current()
    form = await preview(editor, selection, text)
    assert await editor.current() == before
    restored = ReminderPolicyEdits(editor.inputs, editor.administrator)
    assert await restored.get(form.id, 100, now=NOW) == form
    assert "actor_id" not in repr(form)
    assert await restored.save(form.id, 100, form.revision, 3, now=NOW) == selection.encode()
    after = await restored.current()
    expected = selection.apply(before.policy, selection.value(form.draft))
    assert after.policy == expected
    assert after.revision == before.revision + 1
    assert await restored.inputs.current(100, now=NOW) is None
    await restored.save(form.id, 100, form.revision, 4, now=NOW)
    assert await restored.current() == after


@pytest.mark.parametrize(
    "text", [None, "", "0", "-1", "+4", "4.5", "９", "4 days", "9999999999999999999", "2", "1"]
)
async def test_invalid_quantity_or_schedule_order_keeps_input_and_does_not_reorder(editor, text):
    selection = Selection(Field.INTERVAL, Stage.FIRST, Unit.DAYS)
    origin = await source(editor.inputs.database)
    form = await editor.begin(origin, selection, 1, 1, now=NOW)
    context = await editor.inputs.current(100, now=NOW)
    result = await editor.capture(context, text, 2, now=NOW)
    assert result.invalid
    assert result.form is None
    assert (await editor.inputs.current(100, now=NOW)).awaiting
    assert (await editor.get(form.id, 100, now=NOW)).phase == "input"
    assert (await editor.current()).policy == Policy()


async def test_disabled_intervals_still_participate_in_order_validation(editor):
    disabled = await preview(editor, Selection(Field.ENABLED, Stage.SECOND))
    await editor.save(disabled.id, 100, disabled.revision, 3, now=NOW)
    origin = await source(editor.inputs.database)
    await editor.begin(origin, Selection(Field.INTERVAL, Stage.FIRST, Unit.DAYS), 2, 4, now=NOW)
    accepted = await editor.capture(await editor.inputs.current(100, now=NOW), "2", 5, now=NOW)
    assert accepted.invalid
    assert (await editor.current()).policy.intervals == Policy().intervals


async def test_cancellation_and_input_replacement_disable_old_confirmation(editor):
    form = await preview(editor, Selection(Field.PAID))
    await editor.cancel(form.id, 100, form.revision, 2, now=NOW)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 100, form.revision, 3, now=NOW)
    other = await preview(editor, Selection(Field.TRIAL), start=4)
    await editor.inputs.cancel(100, 5, now=NOW)
    with pytest.raises(SettingsUnavailable):
        await editor.save(other.id, 100, other.revision, 6, now=NOW)
    assert (await editor.current()).policy == Policy()


async def test_two_administrators_cannot_commit_overlapping_snapshots(editor):
    left = await preview(editor, Selection(Field.PAID))
    right = await preview(editor, Selection(Field.TRIAL), actor=200)
    outcomes = await asyncio.gather(
        editor.save(left.id, 100, left.revision, 3, now=NOW),
        editor.save(right.id, 200, right.revision, 3, now=NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(value, str) for value in outcomes) == 1
    assert sum(isinstance(value, SettingsConflict) for value in outcomes) == 1
    policy = (await editor.current()).policy
    assert policy.paid != policy.trial
    assert policy.intervals == Policy().intervals


async def test_saved_receipt_never_reapplies_after_a_later_opposite_toggle(editor):
    first = await preview(editor, Selection(Field.PAID))
    await editor.save(first.id, 100, first.revision, 2, now=NOW)
    second = await preview(editor, Selection(Field.PAID), start=3)
    await editor.save(second.id, 100, second.revision, 4, now=NOW)
    latest = await editor.current()
    await editor.save(first.id, 100, first.revision, 5, now=NOW)
    assert await editor.current() == latest
    assert latest.policy.paid


async def test_concurrent_confirmation_of_one_form_commits_once(editor):
    form = await preview(editor, Selection(Field.TRIAL))
    outcomes = await asyncio.gather(
        editor.save(form.id, 100, form.revision, 2, now=NOW),
        editor.save(form.id, 100, form.revision, 3, now=NOW),
    )
    assert outcomes == [form.selection.encode()] * 2
    assert (await editor.current()).revision == 2
    assert not (await editor.current()).policy.trial


async def test_failure_after_policy_update_rolls_back_policy_receipt_and_input(editor, monkeypatch):
    form = await preview(editor, Selection(Field.PAID))
    before = await editor.current()
    context = await editor.inputs.current(100, now=NOW)

    async def fail(*_args):
        raise RuntimeError("Synthetic input persistence failure")

    with monkeypatch.context() as broken:
        broken.setattr(input_repository, "advance", fail)
        with pytest.raises(RuntimeError, match="Synthetic input persistence failure"):
            await editor.save(form.id, 100, form.revision, 2, now=NOW)
    assert await editor.current() == before
    assert await editor.get(form.id, 100, now=NOW) == form
    assert await editor.inputs.current(100, now=NOW) == context
    await editor.save(form.id, 100, form.revision, 2, now=NOW)
    assert not (await editor.current()).policy.paid


async def test_stale_source_missing_policy_and_revision_exhaustion_reject_new_decisions(editor):
    origin = await source(editor.inputs.database)
    with pytest.raises(SettingsConflict):
        await editor.begin(origin, Selection(Field.PAID), 2, 1, now=NOW)
    async with editor.inputs.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET revision=?", (2**63 - 1,))
    form = await editor.begin(origin, Selection(Field.PAID), 2**63 - 1, 1, now=NOW)
    with pytest.raises(SettingsConflict):
        await editor.save(form.id, 100, form.revision, 2, now=NOW)
    await editor.cancel(form.id, 100, form.revision, 3, now=NOW)
    async with editor.inputs.database.transaction() as connection:
        await connection.execute("UPDATE reminder_settings SET revision=1")
    current = await preview(editor, Selection(Field.PAID), start=4)
    async with editor.inputs.database.transaction() as connection:
        await connection.execute("DELETE FROM reminder_settings")
    with pytest.raises(SettingsUnavailable):
        await editor.save(current.id, 100, current.revision, 5, now=NOW)


async def test_role_owner_expiry_revision_and_duplicate_update_are_guarded(editor):
    form = await preview(editor, Selection(Field.PAID))
    denied = ReminderPolicyEdits(editor.inputs, lambda _: False)
    later = NOW + timedelta(minutes=16)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 200, form.revision, 2, now=NOW)
    with pytest.raises(NavigationUnavailable):
        await denied.save(form.id, 100, form.revision, 2, now=NOW)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 100, form.revision + 1, 2, now=NOW)
    with pytest.raises((SettingsUnavailable, InputUnavailable)):
        await editor.save(form.id, 100, form.revision, 1, now=NOW)
    with pytest.raises((SettingsUnavailable, InputUnavailable)):
        await editor.save(form.id, 100, form.revision, 3, now=later)
    assert (await editor.current()).policy == Policy()


async def test_edit_again_discards_previous_draft_and_rejects_an_old_source_update(editor):
    form = await preview(editor, Selection(Field.INTERVAL, Stage.FOURTH, Unit.HOURS), "6")
    old_context = await editor.inputs.current(100, now=NOW)
    edited = await editor.input_again(form.id, 100, form.revision, 3, now=NOW)
    assert edited.phase == "input"
    assert edited.draft is None
    with pytest.raises(InputUnavailable):
        await editor.capture(old_context, "8", old_context.after_update_id, now=NOW)
    accepted = await editor.capture(await editor.inputs.current(100, now=NOW), "8", 5, now=NOW)
    await editor.save(form.id, 100, accepted.form.revision, 6, now=NOW)
    assert (await editor.current()).policy.intervals[-1] == 8 * 3600


@pytest.mark.parametrize(
    "selection",
    [
        (Field.PAID, Stage.FIRST, None),
        (Field.ENABLED, None, None),
        (Field.INTERVAL, Stage.EXPIRED, Unit.HOURS),
        (Field.INTERVAL, Stage.FIRST, None),
        (Field.ENABLED, Stage.FIRST, Unit.DAYS),
        ("paid", None, None),
    ],
)
def test_invalid_or_expiry_selections_are_unrepresentable(selection):
    with pytest.raises(ValueError):
        Selection(*selection)


def test_policy_codec_and_selection_codec_preserve_exact_values():
    policy = Policy(intervals=(120, 90, 60, 30), enabled=(False, True, False, True))
    assert decode_policy(encode_policy(policy)) == policy
    selection = Selection(Field.INTERVAL, Stage.FIRST, Unit.HOURS)
    assert Selection.decode(selection.encode()) == selection
    with pytest.raises(ValueError):
        selection.apply(policy, True)
