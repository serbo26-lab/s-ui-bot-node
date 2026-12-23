"""Rehearse HOTFIX166 listener policy against synthetic native groups."""

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict

import pytest

from sui_bot import local_access
from sui_bot.integrations.panel.native.groups import NativeGroupFacts
from sui_bot.integrations.panel.native.listeners import parse
from sui_bot.migration.activation import approve
from sui_bot.migration.audit import audit
from sui_bot.migration.exchange import Package
from sui_bot.migration.hotfix166 import extract
from sui_bot.migration.inspection import StagedRead
from sui_bot.migration.local_inbounds import parse_ids, selections
from sui_bot.migration.stage import require_active, stage
from tests.test_hotfix166_source import SCHEMA
from tests.test_migration_rehearsal import approval_files, export, package


def payload():
    data = package()
    data["plans"][0]["group"].update(node_ids=[], compatible=False)
    data["switches"]["trial"] = True
    data["default_inbounds"] = [8]
    data["local_inventory"] = [
        {"id": i, "tag": f"local-{i}", "type": "vless", "enable": True} for i in (7, 8)
    ]
    return data


class Panel:
    def __init__(self, data):
        self.group = NativeGroupFacts.model_validate_json(json.dumps(data["plans"][0]["group"]))
        self.rows = data["local_inventory"]

    async def clients(self):
        return ()

    async def group_facts(self, name):
        assert name == self.group.name
        return self.group

    async def listeners(self):
        return parse({"inbounds": self.rows, "localCredentialTypes": ["vless"]})


async def test_local_only_import_and_read_only_inspection(tmp_path):
    data = payload()
    source = tmp_path / "old.sqlite"
    with closing(sqlite3.connect(source)) as conn:
        conn.executescript(SCHEMA)
        conn.executescript("""
        INSERT INTO tariff_overrides VALUES('Prior',1,'7,7');
        INSERT INTO app_settings VALUES('trial_sui_inbounds','default');
        INSERT INTO trials VALUES(101);
        """)
    data.update(orders=[], restrictions=[], bindings=[], unmapped={}, instruction_pages=[])
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    result = extract(source, original, Package.model_validate_json(json.dumps(data)))
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original
    path, digest = export(tmp_path, result.model_dump(mode="json"))
    target = tmp_path / "candidate.sqlite"
    await stage(tmp_path, path, digest, target)
    db = StagedRead(target)
    panel = Panel(data)
    assert await local_access.resolve(db, panel, "primary", "plan:example") == [7]
    assert await local_access.resolve(db, panel, "primary", "trial") == [8]
    async with db.connect() as conn:
        assert not list(await conn.execute_fetchall("SELECT 1 FROM trial_grants"))
    checked = asdict(await audit(db, panel, "primary"))
    assert checked["changed_groups"] == checked["unready"] == 0
    panel.rows[1]["enable"] = False
    assert (await audit(db, panel, "primary")).unready == 1
    panel.rows[0]["tag"] = "reused"
    assert (await audit(db, panel, "primary")).unready == 2


def test_disabled_settings_override_stale_ids():
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.executescript(SCHEMA)
        conn.executescript("""
        INSERT INTO tariff_overrides VALUES('example',0,'7');
        INSERT INTO app_settings VALUES('trial_double_vpn_enabled','0');
        INSERT INTO app_settings VALUES('trial_sui_inbounds','8');
        """)
        settings = Package.model_validate_json(json.dumps(payload()))
        data = selections(conn, settings)
        assert data.plans[0].group.local_ids == []
        assert data.trial_inbounds == ()
        conn.execute("INSERT INTO tariff_overrides VALUES('Prior',1,'8')")
        with pytest.raises(ValueError, match="Ambiguous"):
            selections(conn, settings)


@pytest.mark.parametrize("raw", ["default", "-", "0", "1,abc", "-2", ","])
def test_bad_or_missing_default_rejected(raw):
    with pytest.raises(ValueError):
        parse_ids(raw, ())


async def test_mixed_plan_and_node_only_trial(tmp_path):
    data = payload()
    data["plans"][0]["group"].update(node_ids=[5], compatible=True, local_ids=[7])
    data["trial_inbounds"] = []
    path, digest = export(tmp_path, data)
    target = tmp_path / "candidate.sqlite"
    await stage(tmp_path, path, digest, target)
    panel = Panel(data)
    panel.group = panel.group.model_copy(update={"local_ids": None})
    db = StagedRead(target)
    assert (await audit(db, panel, "primary")).unready == 0
    panel.rows.clear()
    assert (await audit(db, panel, "primary")).unready == 1


async def test_listener_identity_blocks_activation_until_verified(tmp_path):
    data = payload()
    data["plans"][0]["group"]["local_ids"] = [7]
    data.update(trial_inbounds=[8], unmapped={}, orders=[data["orders"][0]])
    path, digest = export(tmp_path, data)
    target = tmp_path / "candidate.sqlite"
    await stage(tmp_path, path, digest, target)
    db = StagedRead(target)
    panel = Panel(data)
    panel.group = panel.group.model_copy(update={"local_ids": None})
    panel.rows[0]["type"] = "vmess"
    review = approval_files(tmp_path, target, digest)
    native = tmp_path / "native-review.json"

    async def submit():
        report = json.loads(native.read_text())
        report["inventory"] = asdict(await audit(db, panel, "primary"))
        native.write_text(json.dumps(report))
        evidence = json.loads(review.read_text())
        evidence.update(
            media_checked=True,
            native_comparison_digest=hashlib.sha256(native.read_bytes()).hexdigest(),
        )
        review.write_text(json.dumps(evidence))
        await approve(tmp_path, review, hashlib.sha256(review.read_bytes()).hexdigest(), target)

    with pytest.raises(ValueError, match="unresolved discrepancies"):
        await submit()
    panel.rows[0]["type"] = "vless"
    await submit()
    await require_active(db)
