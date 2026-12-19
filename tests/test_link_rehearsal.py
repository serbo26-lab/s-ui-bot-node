"""A stable customer count is not evidence that the projected links stayed stable."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.external_sources.audit import preview
from sui_bot.external_sources.models import SourceUnavailable
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import LinkedClient
from sui_bot.integrations.panel.native.models import NativeClientSummary
from sui_bot.migration import inspection
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from tests.native_panel_fixtures import detail
from tests.test_external_source_catalog import assigned, input_value
from tests.test_external_source_input import VLESS
from tests.trial_fixtures import NOW, Panel, offer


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


@pytest.mark.parametrize(
    "change",
    [
        {"enable": False},
        {"expiry": 1},
        {"group": "Other"},
        {"name": "other-client"},
        {"desc": "TGID=101 PLAN=sample_demo"},
        {"desc": "TGID=100 PLAN=sample_demo changed"},
        {"createdAt": 17},
        {"volume": 1024},
        {"id": 19},
    ],
)
async def test_last_list_after_both_details_invalidates_real_source_preview(rehearsal, change):
    db, panel, first = rehearsal
    catalog = SourceCatalog(db)
    source = await catalog.add(input_value(), revision=1, now=NOW)
    await catalog.edit(source, assigned((VLESS,)), revision=2, now=NOW)
    original = await catalog.read()
    before = await preview(db, panel, "primary", NOW, SourceTrust())
    assert before.differences == 1
    panel.linked_client.reset_mock()
    updated = LinkedClient.model_validate(detail(**change))

    async def current():
        card = updated if panel.linked_client.await_count >= 2 else first
        return (NativeClientSummary.model_validate(card),)

    panel.clients.side_effect = current
    with pytest.raises(SourceUnavailable) as failure:
        await preview(db, panel, "primary", NOW, SourceTrust())
    assert panel.linked_client.await_count == 2
    assert first.name not in str(failure.value)
    assert VLESS not in str(failure.value)
    assert await catalog.read() == original
    if change == {"enable": False}:
        panel.linked_client.return_value = updated
        assert (await preview(db, panel, "primary", NOW, SourceTrust())).differences == 0


async def test_list_order_usage_and_online_changes_do_not_invalidate_projection(rehearsal):
    db, panel, first = rehearsal
    second = LinkedClient.model_validate(detail(id=200, name="second"))
    other = NativeClientSummary.model_validate(second)
    panel.linked_client.side_effect = lambda key: second if key == second.id else first

    async def current():
        card = NativeClientSummary.model_validate(first)
        if panel.linked_client.await_count >= 2:
            return other, card.model_copy(update={"up": 77, "down": 12, "online_at": 33})
        return card, other

    panel.clients.side_effect = current
    assert (await preview(db, panel, "primary", NOW, SourceTrust())).eligible == 2


async def test_outer_inventory_cannot_mask_final_disable(rehearsal, monkeypatch):
    db, panel, _ = rehearsal
    panel.group_facts = Panel().group_facts
    root = db.path.parent
    candidate = root / "candidate.sqlite"
    candidate.write_bytes(db.path.read_bytes())
    candidate.chmod(0o600)
    config = SimpleNamespace(
        database=candidate,
        panel=SimpleNamespace(key="primary", token_file=candidate),
        source_trust=SourceTrust(),
    )
    monkeypatch.chdir(root)
    monkeypatch.setattr(inspection, "load_settings", lambda _: config)
    monkeypatch.setattr(inspection, "NativePanelClient", lambda _: nullcontext(panel))
    monkeypatch.setattr(inspection, "checkpoint", AsyncMock(return_value=({}, b"test")))
    project = inspection.preview

    async def disable_after_projection(*args, **kwargs):
        result = await project(*args, **kwargs)
        panel.clients.return_value = (NativeClientSummary.model_validate(detail(enable=False)),)
        return result

    monkeypatch.setattr(inspection, "preview", disable_after_projection)
    before = candidate.read_bytes()
    with pytest.raises(SourceUnavailable):
        await inspection.inspect_candidate(root / "unused")
    assert candidate.read_bytes() == before
