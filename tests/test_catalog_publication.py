"""Reviewed visibility targets preserve commercial terms and perform no panel mutation."""

import asyncio
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import aiosqlite
import pytest
from pydantic import ValidationError

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.models import GroupChanged, GroupUnavailable
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.models import CatalogConflict, CatalogUnavailable, OfferMetadata, SaleState
from sui_bot.catalog.publication.models import PublicationUnavailable, VisibilityProposal
from sui_bot.catalog.publication.service import CatalogVisibility
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW, TERMS
from tests.test_catalog_editing import source
from tests.test_catalog_group_binding import Reader


@pytest.fixture
async def catalog(tmp_path):
    database = Database(tmp_path / "publication.sqlite")
    await migrate(database)
    drafts = CatalogDrafts(database)
    await drafts.create("example", OfferMetadata(title="Public offer"), now=NOW)
    await drafts.add_period("example", "month", TERMS, expected_revision=1, now=NOW)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    reader = Reader()
    reader.group = reader.group.model_copy(update={"node_ids": (1,)})
    bindings = GroupBindings(inputs, reader, "panel-one", clock=lambda: NOW)
    origin = await source(database)
    form = await bindings.begin(origin, "example", 2, "Exact group", 1)
    await bindings.save(form.id, 100, form.revision, 2)
    reader.calls = 0
    clock = SimpleNamespace(now=NOW)
    return SimpleNamespace(
        database=database,
        drafts=drafts,
        entries=CatalogEntries(database),
        reader=reader,
        bindings=bindings,
        origin=origin,
        clock=clock,
        service=CatalogVisibility(database, reader, "panel-one", clock=lambda: clock.now),
    )


async def preview(catalog, target=SaleState.PUBLISHED):
    current = await catalog.entries.get("example")
    return await catalog.service.preview(catalog.origin, "example", current.revision, target)


async def read_rows(catalog, table):
    async with (
        catalog.database.connect() as connection,
        connection.execute("SELECT * FROM " + table) as cursor,
    ):
        return [dict(row) for row in await cursor.fetchall()]


async def test_preview_is_readonly_and_confirmation_changes_only_explicit_sale_state(catalog):
    before = await catalog.entries.get("example")
    mapping = await catalog.bindings.binding("example")
    proposal = await preview(catalog)
    assert await catalog.entries.get("example") == before
    assert proposal.group.locations_count == 1
    assert proposal.group.ip_limit.mode == "unlimited"
    assert catalog.reader.calls == 1
    saved = await catalog.service.confirm(catalog.origin, proposal)
    assert saved.state == SaleState.PUBLISHED
    assert saved.revision == before.revision + 1
    assert saved.periods == before.periods
    assert saved.metadata == before.metadata
    assert await catalog.bindings.binding("example") == mapping
    assert catalog.reader.calls == 2
    with pytest.raises(CatalogUnavailable):
        await catalog.drafts.get("example")


async def test_hidden_offer_remains_readable_with_all_renewable_period_terms(catalog):
    published = await catalog.service.confirm(catalog.origin, await preview(catalog))
    hidden = await catalog.service.preview(
        catalog.origin, "example", published.revision, SaleState.HIDDEN
    )
    catalog.reader.failure = PanelError("unavailable", retryable=True)
    calls = catalog.reader.calls
    saved = await catalog.service.confirm(catalog.origin, hidden)
    assert saved.state == SaleState.HIDDEN
    assert saved.periods == published.periods
    assert saved.metadata == published.metadata
    assert await catalog.entries.get("example") == saved
    assert catalog.reader.calls == calls
    assert await catalog.bindings.binding("example") == hidden.binding


async def test_visibility_never_returns_a_published_offer_to_editable_draft(catalog):
    await catalog.service.confirm(catalog.origin, await preview(catalog))
    with pytest.raises(PublicationUnavailable):
        await preview(catalog, SaleState.DRAFT)
    assert (await catalog.entries.get("example")).state == SaleState.PUBLISHED


async def test_parallel_confirmations_have_one_revision_change_and_stale_replay_is_harmless(
    catalog,
):
    proposal = await preview(catalog)
    outcomes = await asyncio.gather(
        *(catalog.service.confirm(catalog.origin, proposal) for _ in range(5)),
        return_exceptions=True,
    )
    assert sum(not isinstance(item, Exception) for item in outcomes) == 1
    assert sum(isinstance(item, CatalogConflict) for item in outcomes) == 4
    hidden = await preview(catalog, SaleState.HIDDEN)
    await catalog.service.confirm(catalog.origin, hidden)
    with pytest.raises(CatalogConflict):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.HIDDEN


async def test_proposal_serialization_and_service_restart_preserve_reviewed_facts(catalog):
    proposal = await preview(catalog)
    restored = VisibilityProposal.model_validate_json(proposal.model_dump_json())
    service = CatalogVisibility(catalog.database, catalog.reader, "panel-one", clock=lambda: NOW)
    assert (await service.confirm(catalog.origin, restored)).state == SaleState.PUBLISHED
    assert restored == proposal


@pytest.mark.parametrize("missing", ["binding", "periods", "disabled_periods"])
async def test_incomplete_offer_is_rejected_before_panel_io(catalog, missing):
    async with catalog.database.transaction() as connection:
        if missing == "binding":
            await connection.execute("DELETE FROM catalog_native_group_bindings")
        elif missing == "periods":
            await connection.execute("DELETE FROM catalog_periods")
        else:
            await connection.execute("UPDATE catalog_periods SET enabled=0")
    with pytest.raises(PublicationUnavailable):
        await preview(catalog)
    assert catalog.reader.calls == 0
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


@pytest.mark.parametrize("fault", ["wrong_name", "different_configuration", "unavailable"])
async def test_ineligible_current_group_cannot_authorize_publication(catalog, fault):
    if fault == "different_configuration":
        catalog.service.panel_key = "another-configuration"
    elif fault == "unavailable":
        catalog.reader.failure = PanelError("group_unavailable", status=200)
    else:
        catalog.reader.group = catalog.reader.group.model_copy(update={"name": "Other"})
    with pytest.raises((GroupUnavailable, PanelError)):
        await preview(catalog)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


@pytest.mark.parametrize("facts", [{"node_ids": ()}, {"compatible": False}])
async def test_unready_group_blocks_publication_and_retained_old_review(catalog, facts):
    proposal = await preview(catalog)
    catalog.reader.group = catalog.reader.group.model_copy(update=facts)
    old = proposal.model_copy(update={"group": catalog.reader.group})
    restored = VisibilityProposal.model_validate_json(old.model_dump_json())
    with pytest.raises(GroupUnavailable):
        await preview(catalog)
    with pytest.raises(GroupChanged):
        await catalog.service.confirm(catalog.origin, proposal)
    with pytest.raises(GroupUnavailable):
        await catalog.service.confirm(catalog.origin, restored)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


async def test_changed_group_after_preview_retains_original_draft(catalog):
    proposal = await preview(catalog)
    catalog.reader.group = catalog.reader.group.model_copy(update={"node_ids": (2,)})
    with pytest.raises(GroupChanged):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


async def test_offer_edit_during_preview_read_requires_another_review(catalog):
    async def edit():
        await catalog.drafts.edit_metadata(
            "example", OfferMetadata(title="Changed"), expected_revision=3, now=NOW
        )

    catalog.reader.hook = edit
    with pytest.raises(CatalogConflict):
        await preview(catalog)
    current = await catalog.entries.get("example")
    assert current.state == SaleState.DRAFT
    assert current.metadata.title == "Changed"


async def test_offer_edit_during_confirmation_read_cannot_be_overwritten(catalog):
    proposal = await preview(catalog)

    async def edit():
        await catalog.drafts.edit_period(
            "example",
            "month",
            TERMS.model_copy(update={"price_minor": 15000}),
            expected_revision=3,
            now=NOW,
            enabled=True,
        )

    catalog.reader.hook = edit
    with pytest.raises(CatalogConflict):
        await catalog.service.confirm(catalog.origin, proposal)
    current = await catalog.entries.get("example")
    assert current.state == SaleState.DRAFT
    assert current.periods[0].terms.price_minor == 15000


async def test_mapping_replacement_during_confirmation_cannot_publish_the_wrong_group(catalog):
    proposal = await preview(catalog)

    async def changed():
        async with catalog.database.transaction() as connection:
            await connection.execute(
                "UPDATE catalog_native_group_bindings SET group_name='another-group'"
            )

    catalog.reader.hook = changed
    with pytest.raises(CatalogConflict):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


async def test_both_remote_reads_allow_an_unrelated_sql_writer(catalog):
    async with catalog.database.transaction() as connection:
        await connection.execute("CREATE TABLE write_proof(n INTEGER)")

    async def write():
        async def change():
            async with catalog.database.transaction() as connection:
                await connection.execute("INSERT INTO write_proof(n) VALUES(1)")

        await asyncio.wait_for(change(), timeout=2)

    catalog.reader.hook = write
    proposal = await preview(catalog)
    await catalog.service.confirm(catalog.origin, proposal)
    assert len(await read_rows(catalog, "write_proof")) == 2


async def test_expiry_during_panel_read_prevents_publication(catalog):
    proposal = await preview(catalog)

    async def advance():
        catalog.clock.now = catalog.origin.expires_at + timedelta(seconds=1)

    catalog.reader.hook = advance
    with pytest.raises(NavigationUnavailable):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


async def test_sql_failure_rolls_back_state_and_revision(catalog):
    proposal = await preview(catalog)
    before = await catalog.entries.get("example")
    async with catalog.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_visibility BEFORE UPDATE OF state ON catalog_offers "
            "BEGIN SELECT RAISE(ABORT,'Synthetic publication failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic publication failure"):
        await catalog.service.confirm(catalog.origin, proposal)
    assert await catalog.entries.get("example") == before


async def test_repeated_already_hidden_target_does_not_advance_the_revision(catalog):
    await catalog.service.confirm(catalog.origin, await preview(catalog, SaleState.HIDDEN))
    before = await catalog.entries.get("example")
    proposal = await preview(catalog, SaleState.HIDDEN)
    assert await catalog.service.confirm(catalog.origin, proposal) == before
    assert catalog.reader.calls == 0


async def test_panel_failure_and_cancellation_leave_the_proposal_unapplied(catalog):
    proposal = await preview(catalog)
    catalog.reader.failure = PanelError("unavailable", retryable=True)
    with pytest.raises(PanelError):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT
    catalog.reader.failure = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await catalog.service.confirm(catalog.origin, proposal)
    assert (await catalog.entries.get("example")).state == SaleState.DRAFT


async def test_non_admin_and_stale_sources_are_rejected_before_panel_io(catalog):
    with pytest.raises(NavigationUnavailable):
        await catalog.service.preview(
            replace(catalog.origin, requires_admin=False), "example", 3, SaleState.PUBLISHED
        )
    await NavigationRepository(catalog.database).close(
        callback_data(catalog.origin.token, "close"), 100, 100, 10, now=NOW, administrator=True
    )
    with pytest.raises(NavigationUnavailable):
        await preview(catalog)
    assert catalog.reader.calls == 0


async def test_unconfigured_panel_can_hide_but_never_publish(catalog):
    service = CatalogVisibility(catalog.database, None, None, clock=lambda: NOW)
    with pytest.raises(GroupUnavailable):
        await service.preview(catalog.origin, "example", 3, SaleState.PUBLISHED)
    proposal = await service.preview(catalog.origin, "example", 3, SaleState.HIDDEN)
    assert (await service.confirm(catalog.origin, proposal)).state == SaleState.HIDDEN


def test_invalid_publication_proposal_cannot_omit_or_mismatch_reviewed_facts():
    with pytest.raises(ValidationError):
        VisibilityProposal(
            offer_key="example",
            base_revision=1,
            previous="draft",
            target="published",
            binding=None,
            group=None,
        )
