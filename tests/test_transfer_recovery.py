"""Only an operator can retire a verified, receiptless tariff move after a crash."""

import json

import pytest

from sui_bot.catalog.binding.maintenance import Maintenance
from sui_bot.catalog.binding.models import GroupChanged
from sui_bot.catalog.binding.recovery import reconcile
from sui_bot.integrations.panel.native.client import ClientForSave
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_catalog_transfers import move, phases
from tests.trial_fixtures import NOW
from tests.trial_fixtures import issuance as issuance


@pytest.fixture
async def stopped(issuance, native_settings):
    db, panel = issuance.database, issuance.panel
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example Group'")
    ops, plan, view = await move(issuance)
    await ops.approve(view, plan, NOW)
    panel.settings = native_settings.model_copy(update={"conditional_client_writes": True})
    panel.revision = "a" * 64

    async def current(index):
        assert index == panel.cards[0]["id"]
        return ClientForSave.model_validate({"client": panel.cards[0], "revision": panel.revision})

    panel.client_for_save = current

    async def crash(edit):
        panel.writes.append(edit)
        panel.cards[0]["group"] = edit.group
        raise InterruptedError()

    panel.edit_access = crash
    worker = Maintenance(db, panel, "primary")
    with pytest.raises(InterruptedError):
        await worker.scan()
    await Maintenance(db, panel, "primary").scan()
    assert await phases(db) == ["claimed"]
    return db, panel


async def test_reconcile_one_observed_transfer_never_reports_a_write(stopped):
    db, panel = stopped
    preview = await reconcile(db, panel, "primary", 1)
    assert set(preview) == {"item", "state", "sha256"}
    assert "TGID" not in json.dumps(preview)
    assert await phases(db) == ["claimed"]
    digest = preview["sha256"]
    assert await reconcile(db, panel, "primary", 1, digest) == {"item": 1, "state": "superseded"}
    with pytest.raises(GroupChanged):
        await reconcile(db, panel, "primary", 1, digest)
    await Maintenance(db, panel, "primary").scan()
    assert len(panel.writes) == 1
    assert await phases(db) == ["superseded"]
    async with db.connect() as conn:
        assert not await conn.execute_fetchall("SELECT * FROM native_edit_receipts")


@pytest.mark.parametrize("event", ["owner", "revision", "group", "counter", "stale", "rejection"])
async def test_changed_evidence_does_not_close_a_transfer(stopped, event):
    db, panel = stopped
    proof = (await reconcile(db, panel, "primary", 1))["sha256"]
    if event == "owner":
        panel.cards[0]["desc"] = "TGID=101 PLAN=example"
    if event == "revision":
        panel.revision = "b" * 64
    if event == "group":
        panel.group = panel.group.model_copy(update={"node_ids": (2,)})
    if event == "counter":
        panel.cards[0]["down"] = 0
    if event == "stale":
        proof = "x" * 64
    if event == "rejection":
        async with db.transaction() as conn:
            await conn.execute(
                "INSERT INTO native_edit_receipts(maintenance,outcome,recorded_at) "
                "VALUES(1,'rejected',1)"
            )
    with pytest.raises(GroupChanged):
        await reconcile(db, panel, "primary", 1, proof)
    assert await phases(db) == ["claimed"]
    assert len(panel.writes) == 1


async def test_concurrent_local_change_aborts_confirmation(stopped):
    db, panel = stopped
    proof = (await reconcile(db, panel, "primary", 1))["sha256"]
    get = panel.client_for_save

    async def competing_change(index):
        async with db.transaction() as conn:
            await conn.execute("UPDATE access_maintenance SET phase='review'")
        return await get(index)

    panel.client_for_save = competing_change
    with pytest.raises(GroupChanged):
        await reconcile(db, panel, "primary", 1, proof)
    assert await phases(db) == ["review"]
    assert len(panel.writes) == 1


def test_cli_holds_intake_locks_and_hides_bad_arguments(stopped, tmp_path, monkeypatch, capsys):
    import sys
    from contextlib import nullcontext

    from sui_bot.catalog.binding import recovery
    from sui_bot.cli import main
    from sui_bot.config import Settings
    from sui_bot.service import ownership

    db, panel = stopped
    config = tmp_path / "private.toml"
    config.touch(mode=0o600)
    db.path.chmod(0o600)
    panel.settings.token_file.chmod(0o600)
    settings = Settings.model_validate(
        {
            "panel": panel.settings,
            "database": db.path,
            "content_file": tmp_path / "unused",
            "telegram": {
                "token_file": tmp_path / "unused",
                "administrators": [42],
                "expected_bot_id": 321,
            },
        }
    )
    monkeypatch.setattr(recovery, "load_settings", lambda _: settings)
    args = ["sui-bot", "reconcile-transfer", "--config", str(config), "--item", "1"]
    monkeypatch.setattr(sys, "argv", args)
    with ownership(db.path, 321), pytest.raises(SystemExit):
        main()
    streams = capsys.readouterr()
    assert not streams.out
    assert not streams.err
    monkeypatch.setattr(sys, "argv", args + ["--source", "private-argument"])
    with pytest.raises(SystemExit):
        main()
    assert "private-argument" not in capsys.readouterr().err
    monkeypatch.setattr(recovery, "NativePanelClient", lambda _: nullcontext(panel))
    monkeypatch.setattr(sys, "argv", args)
    main()
    review = json.loads(capsys.readouterr().out)
    assert review["state"] == "target_observed"
    monkeypatch.setattr(sys, "argv", args + ["--sha256", review["sha256"]])
    main()
    assert json.loads(capsys.readouterr().out) == {"item": 1, "state": "superseded"}
