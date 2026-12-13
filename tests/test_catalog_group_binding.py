"""Confirmed group mappings revalidate real read-port facts outside local write transactions."""

import asyncio
from dataclasses import replace
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.catalog.editing.interaction import FEATURE as METADATA
from sui_bot.catalog.editing.interaction import CatalogEdits
from sui_bot.catalog.editing.models import EditField
from sui_bot.catalog.editing.store import cancel_context as cancel_metadata
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, OfferMetadata
from sui_bot.catalog.repository import CatalogDrafts
from sui_bot.content.models import RichText
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.models import AccessProfile, Capabilities
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


class Reader:
    def __init__(self):
        self.profile = AccessProfile(
            id="group-one",
            name="Exact group",
            revision=1,
            enabled=True,
            locations={"count": 0, "availability": "available"},
            ip_limit={"mode": "unlimited", "limit": None},
        )
        self.panel_id, self.calls, self.hook, self.failure = "panel-one", 0, None, None
        self.reads = ("access_profiles.list", "access_profiles.get")

    async def capabilities(self):
        return Capabilities(
            contract_version="1",
            panel_id=self.panel_id,
            commands=(),
            link_formats=(),
            max_page_size=100,
            supported_reads=self.reads,
        )

    async def access_profile(self, identifier):
        self.calls += 1
        if self.failure:
            raise self.failure
        if self.hook:
            await self.hook()
        return self.profile


@pytest.fixture
async def feature(tmp_path):
    database = Database(tmp_path / "bindings.sqlite")
    await migrate(database)
    drafts = CatalogDrafts(database)
    await drafts.create("example", OfferMetadata(title="Independent public title"), now=NOW)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    inputs.register(METADATA, cancel_metadata)
    reader = Reader()
    return (
        GroupBindings(inputs, reader, "panel-one", clock=lambda: NOW),
        reader,
        drafts,
        await source(database),
    )


async def preview(feature):
    edits, _, _, origin = feature
    return await edits.begin(origin, "example", 1, "group-one", 1)


async def test_nonadvertised_detail_cannot_create_or_confirm_a_group_mapping(feature):
    edits, reader, drafts, origin = feature
    reader.reads = ()
    with pytest.raises(PanelError, match="read_not_supported"):
        await edits.begin(origin, "example", 1, "group-one", 1)
    assert reader.calls == 0
    assert await edits.inputs.current(100, now=NOW) is None
    reader.reads = ("access_profiles.get",)
    form = await preview(feature)
    reader.reads = ()
    with pytest.raises(PanelError, match="read_not_supported"):
        await edits.save(form.id, 100, form.revision, 2)
    assert await edits.binding("example") is None
    assert (await drafts.get("example")).revision == 1
    assert await edits.inputs.current(100, now=NOW) is not None


async def test_group_binding_is_local_confirmed_stable_and_replay_does_not_read_panel_again(
    feature,
):
    edits, reader, drafts, _ = feature
    form = await preview(feature)
    assert form.profile.name == "Exact group"
    assert await edits.binding("example") is None
    assert (await drafts.get("example")).revision == 1
    assert not (await edits.inputs.current(100, now=NOW)).awaiting
    restored = GroupBindings(edits.inputs, reader, "panel-one", clock=lambda: NOW)
    assert (await restored.get(form.id, 100)).profile == form.profile
    assert await restored.save(form.id, 100, form.revision, 2) == "example"
    saved = await edits.binding("example")
    assert saved.profile_id == "group-one"
    assert saved.panel_id == "panel-one"
    assert saved.profile_revision == 1
    assert (await drafts.get("example")).metadata.title == "Independent public title"
    assert (await drafts.get("example")).revision == 2
    assert await edits.inputs.current(100, now=NOW) is None
    reader.failure = PanelError("unavailable", retryable=True)
    assert await edits.save(form.id, 100, form.revision, 2) == "example"
    assert reader.calls == 2
    assert await edits.binding("example") == saved


@pytest.mark.parametrize(
    "fields",
    [
        {"revision": 2},
        {"revision": 1 << 63},
        {"name": "Renamed group"},
        {"id": "wrong-group"},
        {"enabled": False},
        {"locations": {"count": 2, "availability": "available"}},
        {"locations": {"count": None, "availability": "unavailable"}},
        {"ip_limit": {"mode": "limited", "limit": 2}},
        {"ip_limit": {"mode": "unavailable", "limit": None}},
    ],
)
async def test_changed_or_unavailable_group_facts_keep_the_preview_and_do_not_apply(
    feature, fields
):
    edits, reader, drafts, _ = feature
    form = await preview(feature)
    reader.profile = AccessProfile.model_validate(reader.profile.model_dump() | fields)
    with pytest.raises((GroupChanged, GroupUnavailable)):
        await edits.save(form.id, 100, form.revision, 2)
    assert (await edits.get(form.id, 100)).profile == form.profile
    assert await edits.binding("example") is None
    assert (await drafts.get("example")).revision == 1


async def test_failed_panel_read_or_wrong_panel_does_not_consume_the_preview(feature):
    edits, reader, drafts, _ = feature
    form = await preview(feature)
    reader.failure = PanelError("transport_error", retryable=True)
    with pytest.raises(PanelError):
        await edits.save(form.id, 100, form.revision, 2)
    reader.failure, reader.panel_id = None, "other-panel"
    with pytest.raises(GroupUnavailable):
        await edits.save(form.id, 100, form.revision, 2)
    assert (await edits.get(form.id, 100)).phase == "preview"
    assert (await drafts.get("example")).revision == 1


async def test_both_remote_reads_allow_another_sqlite_writer_to_commit(feature):
    edits, reader, _, _ = feature
    async with edits.inputs.database.transaction() as connection:
        await connection.execute("CREATE TABLE write_proof(value INTEGER NOT NULL)")
        await connection.execute("INSERT INTO write_proof VALUES(0)")

    async def write():
        async with edits.inputs.database.transaction() as connection:
            await connection.execute("UPDATE write_proof SET value=value+1")

    reader.hook = write
    async with asyncio.timeout(3):
        form = await preview(feature)
        await edits.save(form.id, 100, form.revision, 2)
    async with (
        edits.inputs.database.connect() as connection,
        connection.execute("SELECT value FROM write_proof") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 2


async def test_concurrent_confirmations_commit_one_parent_revision_and_mapping(feature):
    edits, _, drafts, _ = feature
    form = await preview(feature)
    result = await asyncio.gather(*(edits.save(form.id, 100, form.revision, 2) for _ in range(2)))
    assert result == ["example", "example"]
    assert (await drafts.get("example")).revision == 2
    assert (await edits.binding("example")).profile_id == "group-one"


async def test_catalog_conflict_during_remote_read_preserves_unrelated_changes(feature):
    edits, reader, drafts, _ = feature
    form = await preview(feature)

    async def rename():
        await drafts.edit_metadata(
            "example", OfferMetadata(title="Concurrent title"), expected_revision=1, now=NOW
        )

    reader.hook = rename
    with pytest.raises(CatalogConflict):
        await edits.save(form.id, 100, form.revision, 2)
    assert await edits.binding("example") is None
    assert (await drafts.get("example")).metadata.title == "Concurrent title"
    assert (await edits.get(form.id, 100)).phase == "preview"


async def test_failed_receipt_after_mapping_write_rolls_back_binding_parent_and_input(feature):
    edits, _, drafts, _ = feature
    form = await preview(feature)
    context = await edits.inputs.current(100, now=NOW)
    async with edits.inputs.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_binding_receipt BEFORE UPDATE ON catalog_binding_forms "
            "WHEN NEW.phase='saved' "
            "BEGIN SELECT RAISE(ABORT,'injected receipt failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await edits.save(form.id, 100, form.revision, 2)
    assert await edits.binding("example") is None
    assert await edits.inputs.current(100, now=NOW) == context
    assert (await drafts.get("example")).revision == 1
    async with edits.inputs.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_binding_receipt")
    await edits.save(form.id, 100, form.revision, 2)
    assert (await edits.binding("example")).profile_id == "group-one"


async def test_expiry_during_network_read_is_rechecked_before_save(feature):
    edits, reader, drafts, _ = feature
    form = await preview(feature)

    async def expire():
        edits.clock = lambda: NOW + timedelta(hours=1)

    reader.hook = expire
    with pytest.raises(GroupUnavailable):
        await edits.save(form.id, 100, form.revision, 2)
    assert await edits.binding("example") is None
    assert (await drafts.get("example")).revision == 1


async def test_stale_source_after_network_read_cannot_cancel_other_feature_input(feature):
    edits, reader, _, origin = feature
    metadata = CatalogEdits(edits.inputs)
    await metadata.begin(origin, EditField.NEW, 1, now=NOW)
    context = await edits.inputs.current(100, now=NOW)

    async def replace_source():
        await source(edits.inputs.database)

    reader.hook = replace_source
    with pytest.raises(NavigationUnavailable):
        await edits.begin(origin, "example", 1, "group-one", 2)
    assert await edits.inputs.current(100, now=NOW) == context


async def test_saved_replay_and_cancel_preserve_newer_input_and_bar_late_answers(feature):
    edits, _, _, origin = feature
    form = await preview(feature)
    await edits.save(form.id, 100, form.revision, 2)
    metadata = CatalogEdits(edits.inputs)
    await metadata.begin(origin, EditField.NEW, 3, now=NOW)
    newer = await edits.inputs.current(100, now=NOW)
    assert await edits.save(form.id, 100, form.revision, 5) == "example"
    assert (await edits.inputs.current(100, now=NOW)).id == newer.id
    late = RichText("Late answer")
    with pytest.raises(InputUnavailable):
        await metadata.capture(newer, late, 4, now=NOW)
    await edits.cancel(form.id, 100, form.revision, 6)
    assert (await edits.inputs.current(100, now=NOW)).id == newer.id


async def test_cancel_does_not_bind_and_live_or_missing_offers_are_rejected(feature):
    edits, reader, drafts, origin = feature
    form = await preview(feature)
    await edits.cancel(form.id, 100, form.revision, 2)
    assert await edits.binding("example") is None
    with pytest.raises(GroupUnavailable):
        await edits.get(form.id, 100)
    with pytest.raises(CatalogUnavailable):
        await edits.begin(origin, "missing", 1, "group-one", 3)
    async with drafts.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='published' WHERE key='example'")
    with pytest.raises(CatalogUnavailable):
        await edits.begin(origin, "example", 1, "group-one", 3)
    assert reader.calls == 1


async def test_wrong_owner_role_and_revision_cannot_rebind_the_catalog(feature):
    edits, _, drafts, origin = feature
    form = await preview(feature)
    with pytest.raises(GroupUnavailable):
        await edits.get(form.id, 101)
    with pytest.raises(GroupUnavailable):
        await edits.save(form.id, 100, form.revision + 1, 2)
    unprivileged = replace(origin, requires_admin=False)
    with pytest.raises(NavigationUnavailable):
        await edits.begin(unprivileged, "example", 1, "group-one", 2)
    assert (await drafts.get("example")).revision == 1


async def test_failed_begin_keeps_the_existing_metadata_input(feature):
    edits, reader, _, origin = feature
    await CatalogEdits(edits.inputs).begin(origin, EditField.NEW, 1, now=NOW)
    context = await edits.inputs.current(100, now=NOW)
    reader.failure = PanelError("transport_error", retryable=True)
    with pytest.raises(PanelError):
        await edits.begin(origin, "example", 1, "group-one", 2)
    assert await edits.inputs.current(100, now=NOW) == context


async def test_another_feature_started_during_remote_validation_is_not_overwritten(feature):
    edits, reader, _, origin = feature
    form = await preview(feature)

    async def open_metadata():
        await CatalogEdits(edits.inputs).begin(origin, EditField.NEW, 2, now=NOW)

    reader.hook = open_metadata
    with pytest.raises(GroupUnavailable):
        await edits.save(form.id, 100, form.revision, 3)
    assert (await edits.inputs.current(100, now=NOW)).feature == METADATA
    assert await edits.binding("example") is None


async def test_draft_rebinding_keeps_one_current_mapping_and_no_publication(feature):
    edits, reader, drafts, origin = feature
    first = await preview(feature)
    await edits.save(first.id, 100, first.revision, 2)
    reader.profile = AccessProfile.model_validate(
        reader.profile.model_dump() | {"id": "second-group", "name": "Second", "revision": 9}
    )
    second = await edits.begin(origin, "example", 2, "second-group", 3)
    assert (await edits.binding("example")).profile_id == "group-one"
    await edits.save(second.id, 100, second.revision, 4)
    current = await edits.binding("example")
    assert current.profile_id == "second-group"
    assert current.profile_revision == 9
    assert (await drafts.get("example")).revision == 3
    async with (
        drafts.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM catalog_group_bindings") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 1


async def test_expired_begin_rechecks_source_after_remote_read(feature):
    edits, reader, _, origin = feature

    async def expire():
        edits.clock = lambda: origin.expires_at

    reader.hook = expire
    with pytest.raises(NavigationUnavailable):
        await edits.begin(origin, "example", 1, "group-one", 1)
    assert await edits.binding("example") is None


async def test_concurrent_saved_receipt_recovers_a_failing_remote_validation(feature):
    edits, reader, drafts, _ = feature
    form = await preview(feature)
    validating, both, committed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def validation():
        if not validating.is_set():
            validating.set()
            await both.wait()
        else:
            both.set()
            await committed.wait()
            raise PanelError("transport_error", retryable=True)

    reader.hook = validation

    async def first():
        result = await edits.save(form.id, 100, form.revision, 2)
        committed.set()
        return result

    async with asyncio.timeout(3):
        first_task = asyncio.create_task(first())
        await validating.wait()
        results = await asyncio.gather(first_task, edits.save(form.id, 100, form.revision, 2))
    assert results == ["example", "example"]
    assert (await drafts.get("example")).revision == 2
    assert (await edits.binding("example")).profile_id == "group-one"
