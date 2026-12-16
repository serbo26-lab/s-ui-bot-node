"""Bot-only trial settings use real transactions and shared restart-safe forms."""

import asyncio
from datetime import timedelta

import pytest

from sui_bot.features.models import Feature, FeatureConflict
from sui_bot.features.repository import FeatureRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.trials.settings import SettingField, SettingsConflict, SettingsUnavailable
from sui_bot.trials.settings_editing import TrialSettingsEdits
from sui_bot.trials.settings_store import FEATURE, cancel_context
from tests.test_catalog_editing import source
from tests.trial_fixtures import NOW


@pytest.fixture
async def editor(tmp_path):
    database = Database(tmp_path / "settings.sqlite")
    await migrate(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    return TrialSettingsEdits(inputs, lambda actor: actor in {100, 200})


async def begin(editor, selected, *, actor=100):
    current = await editor.current()
    origin = await source(editor.inputs.database, actor, route="admin.trial.settings")
    return await editor.begin(
        origin, selected, current.settings.revision, current.policy.revision, 1, now=NOW
    )


async def preview(editor, selected=SettingField.DURATION, value="12", *, actor=100):
    form = await begin(editor, selected, actor=actor)
    if not selected.toggle:
        context = await editor.inputs.current(actor, now=NOW)
        form = (await editor.capture(context, value, 2, now=NOW)).form
    return form


@pytest.mark.parametrize(
    "selected,value",
    [
        (SettingField.DURATION, "12"),
        (SettingField.RETENTION, "0"),
        (SettingField.COOLDOWN, "0"),
        (SettingField.REPEAT, None),
        (SettingField.ENABLED, None),
    ],
)
async def test_preview_restart_save_and_replay_are_one_bot_transaction(editor, selected, value):
    before = await editor.current()
    form = await preview(editor, selected, value)
    assert await editor.current() == before
    restored = TrialSettingsEdits(editor.inputs, editor.administrator)
    assert (await restored.get(form.id, 100, now=NOW)).value == form.value
    result = await restored.save(form.id, 100, form.revision, 3, now=NOW)
    assert result == selected.value
    after = await restored.current()
    assert after.value(selected) == form.value
    assert await restored.inputs.current(100, now=NOW) is None
    await restored.save(form.id, 100, form.revision, 4, now=NOW)
    assert await restored.current() == after
    assert after.settings.revision == before.settings.revision + (selected != SettingField.ENABLED)
    assert "100" not in repr(form)


@pytest.mark.parametrize(
    "selected,value",
    [
        (SettingField.DURATION, "0"),
        (SettingField.DURATION, "-1"),
        (SettingField.DURATION, "2.5"),
        (SettingField.DURATION, "９"),
        (SettingField.DURATION, "9999999999999999999"),
        (SettingField.RETENTION, "-1"),
        (SettingField.COOLDOWN, None),
    ],
)
async def test_invalid_days_keep_input_and_current_policy(editor, selected, value):
    await begin(editor, selected)
    before = await editor.current()
    context = await editor.inputs.current(100, now=NOW)
    accepted = await editor.capture(context, value, 2, now=NOW)
    assert accepted.invalid
    assert accepted.form is None
    assert (await editor.inputs.current(100, now=NOW)).awaiting
    assert await editor.current() == before


async def test_cancel_changes_nothing_and_disables_old_save(editor):
    form = await preview(editor)
    before = await editor.current()
    await editor.cancel(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 100, form.revision, 4, now=NOW)
    assert await editor.current() == before


async def test_concurrent_administrators_cannot_overwrite_another_confirmed_policy(editor):
    first = await preview(editor)
    second = await preview(editor, value="20", actor=200)
    results = await asyncio.gather(
        editor.save(first.id, 100, first.revision, 3, now=NOW),
        editor.save(second.id, 200, second.revision, 3, now=NOW),
        return_exceptions=True,
    )
    assert sum(isinstance(value, str) for value in results) == 1
    assert sum(isinstance(value, SettingsConflict) for value in results) == 1
    assert (await editor.current()).settings.revision == 2


async def test_global_switch_uses_existing_menu_policy_and_replay_does_not_restore_old_value(
    editor,
):
    form = await preview(editor, SettingField.ENABLED)
    menu = FeatureRepository(editor.inputs.database)
    original = await menu.get()
    await menu.configure(
        Feature.TRIAL, not original.enabled(Feature.TRIAL), expected_revision=original.revision
    )
    with pytest.raises(FeatureConflict):
        await editor.save(form.id, 100, form.revision, 2, now=NOW)
    current = await menu.get()
    assert current.enabled(Feature.TRIAL) == bool(form.value)


async def test_saved_switch_replay_after_later_menu_change_is_only_a_receipt(editor):
    form = await preview(editor, SettingField.ENABLED)
    await editor.save(form.id, 100, form.revision, 2, now=NOW)
    menu = FeatureRepository(editor.inputs.database)
    current = await menu.get()
    after = await menu.configure(
        Feature.TRIAL, not bool(form.value), expected_revision=current.revision
    )
    await editor.save(form.id, 100, form.revision, 3, now=NOW)
    assert await menu.get() == after


async def test_role_loss_wrong_actor_expiry_and_stale_revision_cannot_confirm(editor):
    form = await preview(editor)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 200, form.revision, 3, now=NOW)
    denied = TrialSettingsEdits(editor.inputs, lambda _: False)
    with pytest.raises(NavigationUnavailable):
        await denied.save(form.id, 100, form.revision, 3, now=NOW)
    with pytest.raises(SettingsUnavailable):
        await editor.save(form.id, 100, form.revision + 1, 3, now=NOW)
    later = NOW + timedelta(minutes=16)
    with pytest.raises((SettingsUnavailable, InputUnavailable)):
        await editor.save(form.id, 100, form.revision, 4, now=later)
    assert (await editor.current()).settings.duration_days == 10
