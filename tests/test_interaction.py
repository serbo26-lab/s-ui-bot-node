"""Atomic cross-feature input ownership, ordering, restart and upgrade evidence."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.models import EditKind, EditPhase
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.repository import FaqRepository
from sui_bot.interaction.models import Change, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate

NOW = datetime(2026, 12, 12, tzinfo=UTC)
HOUR = timedelta(hours=1)


async def noop(connection, context):
    pass


@pytest.fixture
async def inputs(tmp_path):
    database = Database(tmp_path / "inputs.sqlite")
    await migrate(database)
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE feature_state (reference TEXT PRIMARY KEY,phase TEXT)"
        )
    coordinator = InputCoordinator(database)

    async def cancel(connection, context):
        await connection.execute(
            "UPDATE feature_state SET phase='cancelled' WHERE reference=?", (context.reference,)
        )

    coordinator.register("faq.edit", cancel)
    coordinator.register("support.reply", cancel)
    return coordinator


async def begin(inputs, update_id=100, *, actor=10, feature="faq.edit", reference="one", now=NOW):
    async def build(connection):
        await connection.execute(
            "INSERT INTO feature_state(reference,phase) VALUES(?,'input')", (reference,)
        )
        return Target(reference, True, now + HOUR, "created")

    context, value = await inputs.begin(actor, feature, update_id, build, now=now)
    assert value == "created"
    return context


async def state(inputs, reference):
    async with (
        inputs.database.connect() as connection,
        connection.execute(
            "SELECT phase FROM feature_state WHERE reference=?", (reference,)
        ) as cursor,
    ):
        row = await cursor.fetchone()
    return row[0] if row is not None else None


async def preview(connection, context):
    await connection.execute(
        "UPDATE feature_state SET phase='preview' WHERE reference=?", (context.reference,)
    )
    return Change("previewed", False)


async def finish(connection, context):
    await connection.execute(
        "UPDATE feature_state SET phase='saved' WHERE reference=?", (context.reference,)
    )
    return Change("saved", None)


async def test_context_survives_restart_and_preview_is_not_an_input(inputs):
    context = await begin(inputs)
    restarted = InputCoordinator(Database(inputs.database.path))
    restarted.register("faq.edit", noop)
    assert await restarted.current(10, now=NOW) == context
    result = await restarted.change(context, 101, preview, now=NOW, require_input=True)
    assert result == "previewed"
    current = await restarted.current(10, now=NOW)
    assert not current.awaiting
    assert current.after_update_id == 101
    with pytest.raises(InputUnavailable):
        await restarted.change(context, 102, preview, now=NOW, require_input=True)
    assert await restarted.change(current, 103, finish, now=NOW) == "saved"
    assert await restarted.current(10, now=NOW) is None
    assert await state(inputs, "one") == "saved"


async def test_superseding_feature_cancels_exact_previous_reference(inputs):
    old = await begin(inputs)
    other = await begin(inputs, actor=20, reference="another-actor")
    new = await begin(inputs, 200, feature="support.reply", reference="two")
    assert old.id != new.id
    assert await state(inputs, "one") == "cancelled"
    assert await state(inputs, "two") == "input"
    assert await state(inputs, "another-actor") == "input"
    assert await inputs.current(20, now=NOW) == other
    with pytest.raises(InputUnavailable):
        await inputs.change(old, 201, preview, now=NOW)
    assert await inputs.current(10, now=NOW) == new


@pytest.mark.parametrize("update_id", [99, 100])
async def test_queued_message_cannot_answer_a_new_prompt(inputs, update_id):
    context = await begin(inputs)
    with pytest.raises(InputUnavailable):
        await inputs.change(context, update_id, preview, now=NOW, require_input=True)
    assert await state(inputs, "one") == "input"
    assert await inputs.current(10, now=NOW) == context


async def test_repeated_capture_and_old_cancel_cannot_change_current_context(inputs):
    context = await begin(inputs)
    await inputs.change(context, 110, preview, now=NOW)
    with pytest.raises(InputUnavailable):
        await inputs.change(context, 110, finish, now=NOW)
    with pytest.raises(InputUnavailable):
        await inputs.cancel(10, 109, now=NOW)
    assert await state(inputs, "one") == "preview"


async def test_cursor_survives_finish_and_cancel_without_an_active_context(inputs):
    context = await begin(inputs)
    await inputs.change(context, 120, finish, now=NOW)
    with pytest.raises(InputUnavailable):
        await begin(inputs, 119, reference="late")
    await inputs.cancel(10, 130, now=NOW)
    with pytest.raises(InputUnavailable):
        await begin(inputs, 129, reference="later")
    assert await state(inputs, "late") is None
    assert await state(inputs, "later") is None


async def test_new_context_cancel_and_cursor_are_rolled_back_when_builder_fails(inputs):
    old = await begin(inputs)

    async def fail(connection):
        await connection.execute("INSERT INTO feature_state VALUES('uncommitted','input')")
        raise RuntimeError("Injected builder failure")

    with pytest.raises(RuntimeError, match="Injected"):
        await inputs.begin(10, "support.reply", 200, fail, now=NOW)
    assert await inputs.current(10, now=NOW) == old
    assert await state(inputs, "one") == "input"
    assert await state(inputs, "uncommitted") is None
    await inputs.change(old, 150, preview, now=NOW)


async def test_failed_cancel_hook_rolls_back_its_changes_and_keeps_context(inputs):
    old = await begin(inputs)

    async def fail(connection, context):
        await connection.execute("UPDATE feature_state SET phase='broken'")
        raise RuntimeError("Injected cancellation failure")

    restarted = InputCoordinator(inputs.database)
    restarted.register("faq.edit", fail)
    with pytest.raises(RuntimeError, match="Injected"):
        await restarted.cancel(10, 200, now=NOW)
    assert await state(inputs, "one") == "input"
    assert await restarted.current(10, now=NOW) == old


async def test_failed_transition_rolls_back_domain_and_order_cursor(inputs):
    context = await begin(inputs)

    async def fail(connection, current):
        await preview(connection, current)
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        await inputs.change(context, 200, fail, now=NOW)
    assert await inputs.current(10, now=NOW) == context
    assert await state(inputs, "one") == "input"
    await inputs.change(context, 150, preview, now=NOW)


async def test_cancel_is_atomic_and_does_not_cancel_other_actors(inputs):
    await begin(inputs)
    await begin(inputs, actor=20, reference="two")
    await inputs.cancel(10, 110, now=NOW)
    assert await inputs.current(10, now=NOW) is None
    assert await state(inputs, "one") == "cancelled"
    assert await state(inputs, "two") == "input"


async def test_expired_context_cannot_capture_but_is_cancelled_by_next_feature(inputs):
    context = await begin(inputs)
    later = NOW + HOUR
    assert await inputs.current(10, now=later) is None
    with pytest.raises(InputUnavailable):
        await inputs.change(context, 200, preview, now=later)
    await begin(inputs, 201, reference="two", now=later)
    assert await state(inputs, "one") == "cancelled"


async def test_random_update_id_after_a_week_does_not_lock_out_the_actor(inputs):
    await begin(inputs, 900_000)
    later = NOW + timedelta(days=8)
    context = await begin(inputs, 5, reference="two", now=later)
    assert context.after_update_id == 5
    assert await state(inputs, "one") == "cancelled"


async def test_removed_feature_is_unroutable_and_can_be_replaced_safely(inputs):
    await begin(inputs)
    restarted = InputCoordinator(inputs.database)
    restarted.register("support.reply", noop)
    assert await restarted.current(10, now=NOW) is None
    context = await begin(restarted, 200, feature="support.reply", reference="two")
    assert context.feature == "support.reply"


async def test_parallel_begin_has_one_winner_without_a_partial_feature(inputs):
    results = await asyncio.gather(
        *(begin(inputs, reference=f"same-update-{index}") for index in range(8)),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, BaseException) for result in results) == 1
    assert sum(isinstance(result, InputUnavailable) for result in results) == 7
    async with (
        inputs.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM feature_state") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 1


async def test_parallel_different_features_leave_only_latest_ordered_context(inputs):
    await asyncio.gather(
        begin(inputs, 100, reference="first"),
        begin(inputs, 200, feature="support.reply", reference="second"),
        return_exceptions=True,
    )
    current = await inputs.current(10, now=NOW)
    assert current.reference == "second"
    assert current.after_update_id == 200
    assert await state(inputs, "first") in {None, "cancelled"}


@pytest.mark.parametrize("actor,update_id", [(0, 1), (-1, 1), (True, 1), (1, 0), (1, True)])
async def test_invalid_source_ids_do_not_write_state(inputs, actor, update_id):
    with pytest.raises(ValueError):
        await begin(inputs, update_id, actor=actor)


@pytest.mark.parametrize("name", ["", "UPPER", "a b", "a" * 65])
async def test_invalid_feature_names(inputs, name):
    with pytest.raises(ValueError):
        inputs.register(name, noop)


async def test_duplicate_or_unregistered_feature_is_rejected(inputs):
    with pytest.raises(ValueError):
        inputs.register("faq.edit", noop)
    with pytest.raises(ValueError):
        await begin(inputs, feature="not-registered")


@pytest.mark.parametrize(
    "reference,awaiting,expires_at",
    [
        ("", True, NOW + HOUR),
        ("x" * 129, True, NOW + HOUR),
        ("line\nbreak", True, NOW + HOUR),
        ("delete\x7f", True, NOW + HOUR),
        ("valid", 1, NOW + HOUR),
        ("valid", True, NOW),
        ("valid", True, NOW + timedelta(days=2)),
    ],
)
async def test_invalid_targets_roll_back_feature_writes(inputs, reference, awaiting, expires_at):
    async def build(connection):
        await connection.execute("INSERT INTO feature_state VALUES('uncommitted','input')")
        return Target(reference, awaiting, expires_at, None)

    with pytest.raises(ValueError):
        await inputs.begin(10, "faq.edit", 100, build, now=NOW)
    assert await state(inputs, "uncommitted") is None
    assert await inputs.current(10, now=NOW) is None


async def test_invalid_change_phase_rolls_back_domain_writes(inputs):
    context = await begin(inputs)

    async def invalid(connection, current):
        await preview(connection, current)
        return Change("invalid", 1)

    with pytest.raises(ValueError):
        await inputs.change(context, 200, invalid, now=NOW)
    assert await state(inputs, "one") == "input"
    assert await inputs.current(10, now=NOW) == context


async def test_migration_adopts_a_formatted_faq_preview_without_fabricating_update_ids(tmp_path):
    database = Database(tmp_path / "upgrade.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:6]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    edits = FaqEdits(database)
    draft = await edits.begin(10, EditKind.ROOT, expected_revision=1, now=NOW)
    body = RichText("🌐 Draft", (Entity("bold", 3, 5),))
    draft = await edits.capture(10, 101, body, now=NOW)
    await migrate(database)
    coordinator = InputCoordinator(database)
    coordinator.register("faq.edit", noop)
    context = await coordinator.current(10, now=NOW)
    assert context.reference == draft.id
    assert context.after_update_id == 0
    assert not context.awaiting
    restored = await edits.get(draft.id, 10, now=NOW)
    assert restored.body == body
    assert restored.phase == EditPhase.PREVIEW
    assert (await FaqRepository(database).get(0)).body.text == ""
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM input_cursors") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
