"""Protect SQL copy during a version change, including deliberately identical edits."""

import asyncio
import json
import re
import sqlite3

import pytest

from sui_bot.content import defaults
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentConflict, ContentRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database

OLD = RichText("Old 🎙", (Entity("bold", 0, 3),))
NEW = RichText("New 🎙", (Entity("italic", 0, 3),))


@pytest.fixture
async def registry(tmp_path, monkeypatch):
    path = tmp_path / "resources.json"
    path.write_text("{}")
    keys = ("normal", "same", "tomb", "empty", "variant", "unknown", "changed", "fresh")
    monkeypatch.setattr(defaults, "stock", lambda: dict.fromkeys(keys, NEW))
    previous = dict.fromkeys(keys, [defaults.fingerprint(OLD)])
    monkeypatch.setattr(defaults, "history", lambda: previous)
    db = Database(tmp_path / "copy.db")
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:63])
        await migrations.migrate(db)
    store = ContentRepository(db)
    await store.seed(
        dict.fromkeys(keys[:-1], OLD)
        | {
            "empty": RichText(""),
            "variant": RichText(OLD.text),
            "unknown": RichText("private change"),
            "same": NEW,
        }
    )
    await store.delete("tomb", 1)
    await store.update("changed", OLD, 1)
    await migrations.migrate(db)
    return store, path


async def test_proven_legacy_upgrade_keeps_native_edits_and_rejects_stale_editor(registry):
    store, path = registry
    result = await defaults.synchronize(store.database, path)
    assert result.report() == {
        # The FAQ migration adds two blank root slots before seeding.
        "checked": 10,
        "counts": {
            "added": 1,
            "updated": 1,
            "edited": 1,
            "deleted": 1,
            "empty": 3,
            "review": 2,
            "unchanged": 1,
        },
        "review": ["variant", "unknown"],
    }
    assert "private" not in json.dumps(result.report())
    assert await store.get("normal") == await store.get("fresh") == NEW
    with pytest.raises(KeyError):
        await store.get("tomb")
    assert await store.get("changed") == OLD
    assert await store.get("variant") == RichText(OLD.text)
    assert await store.get("empty") == RichText("")
    with pytest.raises(ContentConflict):
        await store.update("normal", OLD, 1)
    repeat = await defaults.synchronize(store.database, path)
    assert repeat.counts["updated"] == repeat.counts["added"] == 0
    assert (await store.snapshot("normal")).revision == 2


async def test_pre_interface_bundle_upgrades_ticket_navigation_once(tmp_path, monkeypatch):
    # The operator may still point the service at the previous distributed file.
    from hashlib import sha256

    digest = "ce109d175353d11ab305c295bef29cb352fe24a3a7a8e0fa620151527fcc2e1b"
    history = defaults.history()
    assert digest in history["$bundles"]
    key = "support.history.latest"
    previous = RichText("Последние сообщения")
    assert defaults.fingerprint(previous) in history[key]
    db = Database(tmp_path / "interface.sqlite")
    await migrations.migrate(db)
    store = ContentRepository(db)
    custom = RichText("My custom label")
    await store.seed({key: previous, "menu.profile": RichText("Before")})
    await store.update("menu.profile", custom, 1)
    path = tmp_path / "old.json"
    path.write_text(json.dumps({key: {"text": previous.text}}))
    sample = sha256(path.read_bytes()).hexdigest()
    monkeypatch.setitem(history, "$bundles", [*history["$bundles"], sample])

    await defaults.synchronize(db, path)
    assert await store.get(key) == defaults.stock()[key] != previous
    assert await store.get("menu.profile") == custom
    assert await store.get("ux.copy.clash") == defaults.stock()["ux.copy.clash"]
    repeat = await defaults.synchronize(db, path)
    assert repeat.counts["added"] == repeat.counts["updated"] == 0


async def test_two_upgrades_racing_and_subsequent_identical_manual_edit(registry, monkeypatch):
    store, path = registry
    results = await asyncio.gather(*(defaults.synchronize(store.database, path) for _ in range(2)))
    assert sum(r.counts["updated"] for r in results) == 1
    await store.update("normal", NEW, 2)
    monkeypatch.setattr(defaults, "stock", lambda: {"normal": OLD, "fresh": OLD})
    result = await defaults.synchronize(store.database, path)
    assert result.counts == {"edited": 1, "updated": 1, "deleted": 1, "empty": 3, "unmanaged": 4}
    assert len(result.review) == 4
    assert all(key.startswith("sha256:") for key in result.review)
    assert "private" not in json.dumps(result.report())
    assert await store.get("normal") == NEW
    assert await store.get("fresh") == OLD


async def test_import_marker_and_nonstandard_seed_never_claim_legacy_origin(registry):
    store, path = registry
    path.write_text(json.dumps({"normal": {"text": "Other"}}))
    result = await defaults.synchronize(store.database, path)
    assert "normal" in result.review
    assert await store.get("normal") == OLD
    path.write_text("{}")
    async with store.database.transaction() as conn:
        await conn.execute("INSERT INTO migration_checkpoint VALUES(1,'x','y','z','{}')")
    result = await defaults.synchronize(store.database, path)
    assert "normal" in result.review
    assert await store.get("normal") == OLD


async def test_unexpected_error_rolls_back_copy_and_stamps_together(registry):
    store, path = registry
    async with store.database.transaction() as conn:
        await conn.execute(
            "CREATE TRIGGER reject BEFORE INSERT ON content_defaults "
            "BEGIN SELECT RAISE(ABORT,'interrupted'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="interrupted"):
        await defaults.synchronize(store.database, path)
    assert await store.get("normal") == OLD
    with pytest.raises(KeyError):
        await store.get("fresh")
    async with store.database.connect() as conn:
        assert not await conn.execute_fetchall("SELECT * FROM content_defaults")


def test_stock_numeric_labels_use_consistent_units_and_navigation():
    expanded = {
        "день",
        "дня",
        "дней",
        "час",
        "часа",
        "часов",
        "минута",
        "минуты",
        "минут",
        "секунда",
        "секунды",
        "секунд",
        "рубль",
        "рубля",
        "рублей",
    }
    for key, value in defaults.stock().items():
        units = re.findall(r"[\d}]\s+(\w+)", value.text)
        assert expanded.isdisjoint(units), key
        assert not set("·‹›").intersection(value.text), key


def test_known_history_includes_precise_reviewed_resource():
    assert (
        defaults.fingerprint(RichText("✍️ Новое обращение"))
        in defaults.history()["support.input.create_button"]
    )
    assert len(defaults.stock()) >= 1199


@pytest.mark.parametrize("malformed", ["{}", '""', "null", "false"])
async def test_non_array_entity_encodings_are_never_rewritten(registry, malformed):
    store, path = registry
    async with store.database.transaction() as conn:
        await conn.execute("UPDATE content SET entities_json=? WHERE key='normal'", (malformed,))
    result = await defaults.synchronize(store.database, path)
    assert "normal" in result.review
    async with store.database.connect() as conn:
        rows = await conn.execute_fetchall(
            "SELECT entities_json,revision FROM content WHERE key='normal'"
        )
        assert tuple(rows[0]) == (malformed, 1)


async def test_verified_old_bundle_cannot_pin_the_upgrade(registry):
    import hashlib

    store, path = registry
    path.write_text(
        json.dumps({"normal": {"text": OLD.text, "entities": [e.to_dict() for e in OLD.entities]}})
    )
    unknown = await defaults.synchronize(store.database, path)
    assert "normal" in unknown.review
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    defaults.history()["$bundles"] = [digest]
    upgraded = await defaults.synchronize(store.database, path)
    assert upgraded.counts["updated"] == 1
    assert await store.get("normal") == NEW


async def test_content_only_upgrade_before_album_protection(tmp_path, monkeypatch):
    db = Database(tmp_path / "transition.db")
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:64])
        await migrations.migrate(db)
    store = ContentRepository(db)
    await store.seed({"unchanged": OLD})
    await migrations.migrate(db)
    await migrations.migrate(db)
    assert await store.get("unchanged") == OLD
    async with db.connect() as conn:
        assert not await conn.execute_fetchall("SELECT * FROM support_rejected_groups")


@pytest.mark.parametrize("key", ["fresh", "normal"])
async def test_custom_resource_matching_a_legacy_default_survives_stock_restart(registry, key):
    store, path = registry
    path.write_text(
        json.dumps({key: {"text": OLD.text, "entities": [e.to_dict() for e in OLD.entities]}})
    )
    first = await defaults.synchronize(store.database, path)
    assert key in first.review
    assert (await store.snapshot(key)).revision == 1
    assert await store.get(key) == OLD
    path.write_text("{}")
    restarted = ContentRepository(Database(store.database.path))
    for _ in range(2):
        report = await defaults.synchronize(restarted.database, path)
        assert key in report.review
        assert report.counts["updated"] == 0
        assert await restarted.get(key) == OLD
        assert (await restarted.snapshot(key)).revision == 1


async def test_custom_file_provenance_rollback(registry):
    store, path = registry
    path.write_text(json.dumps({"fresh": {"text": "Personal"}}))
    async with store.database.transaction() as conn:
        await conn.execute(
            "CREATE TRIGGER reject_source BEFORE INSERT ON content_custom_sources "
            "BEGIN SELECT RAISE(ABORT,'custom interrupted'); END"
        )
    with pytest.raises(sqlite3.IntegrityError, match="custom interrupted"):
        await defaults.synchronize(store.database, path)
    assert await store.get("normal") == OLD
    with pytest.raises(KeyError):
        await store.get("fresh")


async def test_file_can_pin_an_already_managed_value_across_a_second_upgrade(registry, monkeypatch):
    store, path = registry
    await defaults.synchronize(store.database, path)
    assert (await store.snapshot("normal")).revision == 2
    newer = defaults.stock() | {"normal": RichText("Next release")}
    monkeypatch.setattr(defaults, "stock", lambda: newer)
    path.write_text(
        json.dumps({"normal": {"text": NEW.text, "entities": [e.to_dict() for e in NEW.entities]}})
    )
    assert "normal" in (await defaults.synchronize(store.database, path)).review
    path.write_text("{}")
    report = await defaults.synchronize(store.database, path)
    assert "normal" in report.review
    assert (await store.snapshot("normal")).revision == 2
    assert await store.get("normal") == NEW


@pytest.mark.parametrize("published_first", [False, True])
async def test_recognizing_one_bundle_does_not_authorize_another_override(
    registry, published_first
):
    import hashlib

    store, path = registry
    digests = []
    for indent in (2, 4):
        path.write_text(
            json.dumps(
                {"normal": {"text": OLD.text, "entities": [e.to_dict() for e in OLD.entities]}},
                indent=indent,
            )
        )
        digests.append(hashlib.sha256(path.read_bytes()).hexdigest())
        assert "normal" in (await defaults.synchronize(store.database, path)).review
    defaults.history()["$bundles"] = [digests[0 if published_first else 1]]
    path.write_text("{}")
    result = await defaults.synchronize(store.database, path)
    assert "normal" in result.review
    assert await store.get("normal") == OLD
    defaults.history()["$bundles"] = digests
    assert (await defaults.synchronize(store.database, path)).counts["updated"] == 1
    assert await store.get("normal") == NEW


async def test_upgrade_preserves_existing_custom_digest(tmp_path, monkeypatch):
    db = Database(tmp_path / "source.db")
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:66])
        await migrations.migrate(db)
    await ContentRepository(db).seed({"normal": OLD})
    async with db.transaction() as conn:
        await conn.execute("INSERT INTO content_custom_sources VALUES(?, ?)", ("normal", "a" * 64))
    await migrations.migrate(db)
    async with db.transaction() as conn:
        await conn.execute("INSERT INTO content_custom_sources VALUES(?, ?)", ("normal", "b" * 64))
        rows = await conn.execute_fetchall("SELECT source_digest FROM content_custom_sources")
        assert {row[0] for row in rows} == {"a" * 64, "b" * 64}
        assert not await conn.execute_fetchall("PRAGMA foreign_key_check")
