"""Catalog mutation and actual coordinator intake share one caller-owned transaction."""

from datetime import timedelta

import pytest

from sui_bot.catalog import draft_store
from sui_bot.catalog.models import CatalogUnavailable, OfferMetadata
from sui_bot.interaction.models import Change, InputUnavailable, Target
from sui_bot.interaction.repository import InputCoordinator
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW
from tests.test_catalog_drafts import drafts as drafts


async def context(drafts):
    inputs = InputCoordinator(drafts.database)
    inputs.register("catalog.edit")

    async def begin(_connection):
        return Target("synthetic-source", True, NOW + timedelta(hours=1), None)

    current, _ = await inputs.begin(100, "catalog.edit", 1, begin, now=NOW)
    return inputs, current


async def test_failed_intake_keeps_the_input_and_rolls_back_the_draft(drafts):
    inputs, current = await context(drafts)
    key = "plan_" + current.id

    async def rejected(connection, _current):
        await draft_store.create(connection, key, OfferMetadata(title="Synthetic"), now=NOW)
        raise RuntimeError("Synthetic failure after domain mutation")

    with pytest.raises(RuntimeError):
        await inputs.change(current, 2, rejected, now=NOW, require_input=True)
    assert await inputs.current(100, now=NOW) == current
    with pytest.raises(CatalogUnavailable):
        await drafts.get(key)


async def test_accepted_intake_creates_one_stable_draft_and_cannot_replay_after_restart(drafts):
    inputs, current = await context(drafts)
    key = "plan_" + current.id

    async def accepted(connection, own):
        assert own.id == current.id
        await draft_store.create(connection, key, OfferMetadata(title="Synthetic"), now=NOW)
        return Change(key, None)

    assert await inputs.change(current, 2, accepted, now=NOW, require_input=True) == key
    assert await inputs.current(100, now=NOW) is None
    assert (await CatalogDrafts(drafts.database).get(key)).metadata.title == "Synthetic"
    restarted = InputCoordinator(drafts.database)
    restarted.register("catalog.edit")
    with pytest.raises(InputUnavailable):
        await restarted.change(current, 2, accepted, now=NOW, require_input=True)
    assert (await drafts.get(key)).revision == 1
