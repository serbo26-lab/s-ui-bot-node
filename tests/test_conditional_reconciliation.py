"""Guarded lifecycle checks with an in-memory panel and synthetic clients."""

from datetime import timedelta

from sui_bot.external_sources.application import ApplySources
from sui_bot.external_sources.models import Assignment, Definition, SourceInput
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import ClientForSave
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.pruning import PruneTrials
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


def guarded_panel(panel):
    writes = []

    async def client_for_save(key):
        source = next(card for card in panel.cards if card["id"] == key)
        return ClientForSave.model_validate(
            {"client": {"remark": "", **source}, "revision": "b" * 64}
        )

    async def save_current(guarded, action, data):
        key = guarded.client.id
        writes.append((key, action, data))
        if action == "del":
            panel.cards = [card for card in panel.cards if card["id"] != key]
        else:
            next(card for card in panel.cards if card["id"] == key)["links"] = list(data)

    panel.client_for_save = client_for_save
    panel.save_current = save_current
    return writes


async def test_trial_cleanup_requires_observed_original_and_matching_expiry(issuance):
    panel = issuance.panel
    writes = guarded_panel(panel)
    grant = await issuance.service.issue(100)
    original = panel.cards[0].copy()
    now = NOW + timedelta(days=30)
    history = TrialHistory(issuance.database, panel, "primary")
    await history.observe(now=now)
    panel.cards[0]["createdAt"] += 1
    worker = PruneTrials(issuance.database, panel, clock=lambda: now)
    await worker.scan()
    assert not writes
    panel.cards[0] = original
    await worker.scan()
    await worker.scan()
    assert writes == [(grant.client_id, "del", None)]
    assert panel.cards == []


FEED = "https://feed.example.test/list"


async def assigned_subscription(issuance):
    panel = issuance.panel
    writes = guarded_panel(panel)
    await issuance.service.issue(100)
    manual = {"type": "sub", "remark": "manual", "uri": "https://manual.example.test/feed"}
    panel.cards[0]["links"] = [manual]
    catalog = SourceCatalog(issuance.database)
    value = SourceInput(
        name="Example",
        kind="url",
        delivery="sub",
        source_url=FEED,
        links=({"type": "sub", "uri": FEED},),
    )
    key = await catalog.add(value, revision=(await catalog.read()).revision, now=NOW)
    await catalog.edit(
        key,
        Definition(**value.model_dump(), assignment=Assignment(trial=True)),
        revision=(await catalog.read()).revision,
        now=NOW,
    )
    return panel, writes, manual, catalog, key


async def test_source_application_removes_its_last_source_and_keeps_manual_links(issuance):
    panel, writes, manual, catalog, key = await assigned_subscription(issuance)
    worker = ApplySources(
        issuance.database,
        panel,
        catalog,
        trust=SourceTrust(native_feeds=(FEED,)),
        clock=lambda: NOW,
    )
    await worker.scan()
    await worker.scan()
    assert len(writes) == 1
    assert panel.cards[0]["links"][0] == manual
    assert panel.cards[0]["links"][1]["remark"] == f"bot_external_source:{key}"
    await catalog.remove(key, revision=(await catalog.read()).revision, now=NOW)
    await worker.scan()
    assert panel.cards[0]["links"] == [manual]


async def test_stored_subscription_requires_current_exact_native_approval(issuance):
    panel, writes, manual, catalog, key = await assigned_subscription(issuance)
    denied = ApplySources(issuance.database, panel, catalog, clock=lambda: NOW)
    await denied.scan()
    other = SourceTrust(native_feeds=(FEED + "?other=1",), local_downloads=(FEED,))
    await ApplySources(issuance.database, panel, catalog, trust=other, clock=lambda: NOW).scan()
    assert not writes

    # A restart with approval withdrawn removes only the owned row.
    coincident = dict(manual, uri=FEED)
    managed = dict(coincident, remark=f"bot_external_source:{key}")
    panel.cards[0]["links"] = [manual, managed, coincident]
    await denied.scan()
    await denied.scan()
    assert writes == [(panel.cards[0]["id"], "links", (manual, coincident))]
    assert panel.cards[0]["links"] == [manual, coincident]
