"""One policy source keeps menu visibility distinct from contextual access and obligations."""

import asyncio

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.features import store
from sui_bot.features.models import (
    ENTRY_ONLY,
    MENU_FEATURES,
    Feature,
    FeatureConflict,
    FeatureUnavailable,
    PolicyRevision,
)
from sui_bot.features.repository import FeatureRepository
from sui_bot.information.models import Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate


@pytest.fixture
async def repository(tmp_path):
    database = Database(tmp_path / "feature-policy.sqlite")
    await migrate(database)
    return FeatureRepository(database)


async def test_defaults_have_eight_ordered_roots_and_explicit_format_defaults(repository):
    current = await repository.get()
    assert current.revision == PolicyRevision(local=1, information=1)
    assert [item.value for item in MENU_FEATURES] == [
        "trial",
        "catalog",
        "subscriptions",
        "profile",
        "support",
        "faq",
        "proxy",
        "information",
    ]
    assert set(current.flags) == set(Feature)
    disabled = {Feature.INFORMATION, Feature.SUB_SHADOWROCKET, Feature.SUB_JSON, Feature.SUB_PLAIN}
    assert {key for key, value in current.flags.items() if not value} == disabled
    assert current.enabled(Feature.SUB_HAPP)
    assert current.enabled(Feature.SUB_CLASH)
    with pytest.raises(ValueError):
        Feature("admin")
    with pytest.raises(TypeError):
        current.flags[Feature.FAQ] = False


@pytest.mark.parametrize("feature", list(Feature))
async def test_each_control_is_independent_and_survives_restart_and_migration(repository, feature):
    before = await repository.get()
    desired = not before.enabled(feature)
    saved = await repository.configure(feature, desired, expected_revision=before.revision)
    assert saved.enabled(feature) == desired
    assert saved.revision.local == before.revision.local + 1
    assert all(
        saved.enabled(other) == before.enabled(other) for other in Feature if other != feature
    )
    await migrate(repository.database)
    assert await FeatureRepository(repository.database).get() == saved
    repeated = await repository.configure(feature, desired, expected_revision=saved.revision)
    assert repeated == saved


@pytest.mark.parametrize("feature", list(ENTRY_ONLY))
async def test_hiding_root_entry_preserves_explicit_contextual_access(repository, feature):
    current = await repository.get()
    saved = await repository.configure(feature, False, expected_revision=current.revision)
    assert not saved.root_enabled(feature)
    assert saved.contextual_enabled(feature)


@pytest.mark.parametrize(
    "feature",
    [
        Feature.TRIAL,
        Feature.CATALOG,
        Feature.PROXY,
        Feature.INFORMATION,
        Feature.RENEW,
        Feature.CHANGE,
    ],
)
async def test_disabled_action_or_section_does_not_gain_access_from_context(repository, feature):
    current = await repository.get()
    saved = await repository.configure(feature, False, expected_revision=current.revision)
    assert not saved.contextual_enabled(feature)


@pytest.mark.parametrize("feature", [Feature.RENEW, Feature.CHANGE])
async def test_action_only_controls_cannot_be_misrepresented_as_root_entries(repository, feature):
    current = await repository.get()
    with pytest.raises(ValueError):
        current.root_enabled(feature)


async def test_information_is_one_existing_switch_and_feedback_is_preserved(repository):
    information = InformationRepository(repository.database)
    await information.configure(
        Visibility(enabled=False, feedback_enabled=False), expected_revision=1
    )
    current = await repository.get()
    enabled = await repository.configure(
        Feature.INFORMATION, True, expected_revision=current.revision
    )
    shared = await information.get()
    assert shared.visibility == Visibility(enabled=True, feedback_enabled=False)
    assert enabled.revision.information == shared.revision
    assert enabled.enabled(Feature.INFORMATION)
    await information.configure(
        Visibility(enabled=False, feedback_enabled=True), expected_revision=shared.revision
    )
    assert not (await repository.get()).enabled(Feature.INFORMATION)
    async with (
        repository.database.connect() as connection,
        connection.execute("SELECT key FROM feature_flags WHERE key='information'") as cursor,
    ):
        assert await cursor.fetchone() is None


async def test_information_change_invalidates_old_unified_preview_without_reverting_feedback(
    repository,
):
    current = await repository.get()
    information = InformationRepository(repository.database)
    await information.configure(
        Visibility(enabled=True, feedback_enabled=False), expected_revision=1
    )
    with pytest.raises(FeatureConflict):
        await repository.configure(Feature.FAQ, False, expected_revision=current.revision)
    assert (await repository.get()).enabled(Feature.FAQ)
    assert (await information.get()).visibility == Visibility(enabled=True, feedback_enabled=False)


async def test_two_admins_cannot_silently_overwrite_each_other(repository):
    current = await repository.get()
    outcomes = await asyncio.gather(
        repository.configure(Feature.RENEW, False, expected_revision=current.revision),
        repository.configure(Feature.CHANGE, False, expected_revision=current.revision),
        return_exceptions=True,
    )
    assert sum(isinstance(item, FeatureConflict) for item in outcomes) == 1
    final = await repository.get()
    assert sum(not final.enabled(key) for key in (Feature.RENEW, Feature.CHANGE)) == 1
    assert final.enabled(Feature.CATALOG)


async def test_purchase_renew_and_change_are_independent_controls(repository):
    for selected in (Feature.CATALOG, Feature.RENEW):
        current = await repository.get()
        await repository.configure(selected, False, expected_revision=current.revision)
    final = await repository.get()
    assert not final.enabled(Feature.CATALOG)
    assert not final.enabled(Feature.RENEW)
    assert final.enabled(Feature.CHANGE)


@pytest.mark.parametrize("enabled", [0, 1, None, "true"])
async def test_boolean_visibility_is_not_coerced(repository, enabled):
    current = await repository.get()
    with pytest.raises(ValueError):
        await repository.configure(Feature.FAQ, enabled, expected_revision=current.revision)
    assert await repository.get() == current


@pytest.mark.parametrize("value", [True, 0, -1, 2**63])
def test_policy_revision_is_a_strict_sqlite_integer_pair(value):
    with pytest.raises(ValidationError):
        PolicyRevision(local=value, information=1)


@pytest.mark.parametrize("missing", ["local", "flag", "information"])
async def test_incomplete_settings_fail_closed_instead_of_reintroducing_defaults(
    repository, missing
):
    sql = {
        "local": "DELETE FROM feature_settings",
        "flag": "DELETE FROM feature_flags WHERE key='trial'",
        "information": "DELETE FROM information_settings",
    }[missing]
    async with repository.database.transaction() as connection:
        await connection.execute(sql)
    with pytest.raises(FeatureUnavailable):
        await repository.get()


async def test_local_revision_exhaustion_does_not_coerce_to_sqlite_real(repository):
    async with repository.database.transaction() as connection:
        await connection.execute("UPDATE feature_settings SET revision=?", (2**63 - 1,))
    current = await repository.get()
    with pytest.raises(FeatureConflict):
        await repository.configure(Feature.FAQ, False, expected_revision=current.revision)
    assert await repository.get() == current


async def test_shared_information_revision_exhaustion_is_a_unified_conflict(repository):
    async with repository.database.transaction() as connection:
        await connection.execute("UPDATE information_settings SET revision=?", (2**63 - 1,))
    current = await repository.get()
    with pytest.raises(FeatureConflict):
        await repository.configure(Feature.INFORMATION, True, expected_revision=current.revision)
    assert await repository.get() == current


async def test_receipt_failure_rolls_back_both_shared_information_and_unified_revision(repository):
    before = await repository.get()

    async def failing_transaction():
        async with repository.database.transaction() as connection:
            await store.configure(
                connection, Feature.INFORMATION, True, expected_revision=before.revision
            )
            await connection.execute("INSERT INTO feature_settings(singleton) VALUES(1)")

    with pytest.raises(aiosqlite.IntegrityError):
        await failing_transaction()
    assert await repository.get() == before
    assert not (await InformationRepository(repository.database).get()).visibility.enabled


async def test_format_policy_upgrade_preserves_old_controls_and_never_guesses_current_rows(
    tmp_path, monkeypatch
):
    from sui_bot.features.models import SUBSCRIPTION_DEFAULTS
    from sui_bot.storage import migrations

    monkeypatch.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:74])
    database = Database(tmp_path / "legacy-policy.sqlite")
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:73])
        await migrate(database)
        policy = FeatureRepository(database)
        current = await policy.get()
        saved = await policy.configure(Feature.RENEW, False, expected_revision=current.revision)
        with pytest.raises(FeatureUnavailable):
            await policy.configure(Feature.SUB_HAPP, False, expected_revision=saved.revision)
        assert await policy.get() == saved

    await migrate(database)
    assert await policy.get() == saved
    configured = await policy.configure(Feature.SUB_HAPP, False, expected_revision=saved.revision)
    # A replay on a restored schema must not replace an explicit setting.
    async with database.transaction() as connection:
        await connection.execute("DELETE FROM schema_migrations WHERE version=74")
    await migrate(database)
    assert await policy.get() == configured
    async with database.transaction() as connection:
        await connection.executemany(
            "DELETE FROM feature_flags WHERE key=?", [(key.value,) for key in SUBSCRIPTION_DEFAULTS]
        )
    with pytest.raises(FeatureUnavailable):
        await policy.get()
