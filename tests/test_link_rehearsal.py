"""A stable customer count is not evidence that the projected links stayed stable."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.audit import preview
from sui_bot.external_sources.models import SourceUnavailable
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import LinkedClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.native_panel_fixtures import detail
from tests.trial_fixtures import NOW, offer


@pytest.fixture
async def rehearsal(tmp_path):
    db = Database(tmp_path / "rehearsal.sqlite")
    await migrate(db)
    await offer(db, "sample")
    await CatalogMarkers(db).add("sample_demo", "sample")
    first = LinkedClient.model_validate(detail())
    panel = SimpleNamespace(
        clients=AsyncMock(return_value=(NativeClientSummary.model_validate(first),)),
        linked_client=AsyncMock(return_value=first),
    )
    return db, panel, first


@pytest.mark.parametrize(
    "changes",
    [
        {"enable": False},
        {"expiry": 1},
        {"desc": "TGID=101 PLAN=sample_demo"},
        {"createdAt": 17},
        {"group": "Another"},
        {"links": []},
        {"links": [{"type": "external", "uri": "synthetic"}]},
    ],
)
async def test_card_edit_after_first_read_invalidates_projection(rehearsal, changes):
    db, panel, first = rehearsal
    newer = LinkedClient.model_validate(detail(**changes))

    async def read_then_edit(_):
        panel.clients.return_value = (NativeClientSummary.model_validate(newer),)
        panel.linked_client.side_effect = None
        panel.linked_client.return_value = newer
        return first

    panel.linked_client.side_effect = read_then_edit
    with pytest.raises(SourceUnavailable) as failure:
        await preview(db, panel, "primary", NOW, SourceTrust())
    assert first.links[0]["uri"] not in str(failure.value)


async def test_counter_changes_do_not_invalidate_link_rehearsal(rehearsal):
    db, panel, first = rehearsal
    panel.linked_client.return_value = LinkedClient.model_validate(detail(up=500, onlineAt=100))
    result = await preview(db, panel, "primary", NOW, SourceTrust())
    assert (result.eligible, result.preserved_rows, result.differences) == (1, 1, 0)
    assert first.links[0]["uri"] not in repr(result)


async def test_mismatch_on_detail_read_aborts_before_projection(rehearsal):
    db, panel, first = rehearsal
    panel.linked_client.return_value = first.model_copy(update={"enable": False})
    with pytest.raises(SourceUnavailable):
        await preview(db, panel, "primary", NOW, SourceTrust())
    assert panel.linked_client.await_count == 1
