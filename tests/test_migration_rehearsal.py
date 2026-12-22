"""Generate invented exchange data only. No credentials or real identity required."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.entries import CatalogEntries
from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.migration import activation
from sui_bot.migration.activation import approve, read_approval
from sui_bot.migration.stage import replay, require_active, stage
from sui_bot.payments.reading.archive import ArchivedRecord
from sui_bot.payments.reading.history import History
from sui_bot.referrals.service import summary
from sui_bot.reminders.models import Kind, Observation, Policy, Target
from sui_bot.reminders.queue import ReminderQueue
from sui_bot.storage.database import Database
from tests.trial_fixtures import NOW


def package():
    at = NOW.isoformat()
    terms = {"days": 30, "price_minor": 12000, "quota_bytes": None}
    order = {
        "id": "previous",
        "owner": 101,
        "kind": "purchase",
        "offer": "example",
        "period": "month",
        "terms": terms,
        "charge": {"base_minor": 12000},
        "created": at,
        "provider": "platega",
        "status": "CONFIRMED",
        "transaction": "invented",
        "verified_minor": 12000,
        "verified_at": at,
        "applied_at": at,
        "qualification_at": at,
        "proof_sha256": "b" * 64,
        "unresolved": False,
    }
    return {
        "version": "business-v1",
        "exported_at": at,
        "source_schema": "a" * 64,
        "source_archive": "c" * 64,
        "panel_key": "primary",
        "server_code": "old",
        "customers": [
            {
                "identity": {"telegram_id": i, "username": None, "first_name": "Example"},
                "first_seen": at if i == 101 else None,
                "last_seen": at,
            }
            for i in [101, 102]
        ],
        "restrictions": [
            {
                "id": "f" * 32,
                "actor": 200,
                "customer": 102,
                "blocked": True,
                "reason": "Example",
                "at": at,
            }
        ],
        "plans": [
            {
                "key": "example",
                "title": "Example",
                "aliases": ["Prior"],
                "state": "published",
                "periods": [
                    {"key": "month", "terms": terms, "enabled": True},
                    {"key": "second", "terms": terms | {"days": 14}, "enabled": False},
                ],
                "group": {
                    "name": "Example",
                    "node_ids": [1],
                    "ip_limit": {"mode": "unlimited", "limit": None},
                },
                "verified_at": at,
            }
        ],
        "orders": [
            order,
            order | {"id": "star", "provider": "test_stars", "qualification_at": None},
            order
            | {
                "id": "reversed",
                "transaction": "returned",
                "refunded_minor": 12000,
                "refunded_at": at,
            },
            order
            | {
                "id": "pending",
                "transaction": "pending",
                "terms": None,
                "verified_minor": None,
                "verified_at": None,
                "status": "PENDING",
                "qualification_at": None,
                "applied_at": None,
            },
        ],
        "referral_policy": {"mode": "earned", "first_bp": 500, "step_bp": 250, "cap_bp": 5000},
        "bindings": [{"invitee": 101, "inviter": 102, "at": at}],
        "copy_slots": [
            {"key": "faq.root.title", "text": "Help"},
            {"key": "question", "text": "Topic"},
            {
                "key": "answer",
                "text": "Bold",
                "entities": [{"type": "bold", "offset": 0, "length": 4}],
            },
            {"key": "empty", "text": ""},
            {"key": "missing", "text": "", "deleted": True},
        ],
        "switches": {"trial": False, "information": True},
        "questions": [
            {
                "id": 11,
                "parent": 0,
                "title_key": "question",
                "body_key": "answer",
                "created": at,
                "updated": at,
            }
        ],
        "routes": {"help": 11},
        "instruction_pages": [11],
        "information": {"enabled": True, "feedback_enabled": False},
        "information_links": [
            {"id": "d" * 32, "value": {"label": "Example", "url": "https://example.test/"}}
        ],
        "tickets": [
            {
                "id": 123,
                "customer": 101,
                "username": None,
                "status": "closed",
                "waiting_for": "closed",
                "subject": "Example",
                "created": at,
                "updated": at,
                "closed": at,
                "reopened": None,
                "replied": None,
                "messages": [
                    {"id": 4, "sender": 101, "role": "user", "text": "Test", "at": at},
                    {"id": 5, "sender": 200, "role": "note", "text": "Internal", "at": at},
                    {
                        "id": 6,
                        "sender": 200,
                        "role": "admin",
                        "text": "Example",
                        "kind": "photo",
                        "file_id": "invented-file",
                        "at": at,
                    },
                ],
            }
        ],
        "media_bot_id": 999,
        "proxy_audience": "paid_only",
        "proxies": [
            {
                "id": 10,
                "created": at,
                "updated": at,
                "value": {"title": "Example", "url": "https://proxy.example.test/"},
            }
        ],
        "sources": [
            {
                "id": 8,
                "created": at,
                "updated": at,
                "checked_at": None,
                "check_ok": None,
                "value": {
                    "name": "Synthetic",
                    "kind": "url",
                    "delivery": "sub",
                    "source_url": "https://example.test/feed",
                    "links": [{"type": "sub", "uri": "https://example.test/feed"}],
                    "assignment": {"offer_keys": ["example"]},
                },
            }
        ],
        "reminder_policy": {},
        "reminder_marks": [
            {
                "client": 1,
                "owner": 101,
                "expiry": int(NOW.timestamp()) + 10,
                "stage": "before_4",
                "result": "uncertain",
                "at": at,
            }
        ],
        "excluded_trials": 3,
        "unmapped": {"legacy_runs": 2},
    }


def export(root, payload):
    source = root / "export.json"
    source.write_text(json.dumps(payload))
    return source, hashlib.sha256(source.read_bytes()).hexdigest()


async def settled_candidate(tmp_path):
    payload = package()
    payload["orders"] = [dict(payload["orders"][0], id="166")]
    payload["unmapped"] = {}
    source, digest = export(tmp_path, payload)
    target = tmp_path / "candidate.sqlite"
    await stage(tmp_path, source, digest, target)
    return target, digest


async def test_history_and_explicit_cutover_approval_share_the_staged_evidence(tmp_path):
    target, digest = await settled_candidate(tmp_path)
    db = Database(target)
    history = History(db, lambda actor: actor == 200)
    customer = await history.page(101, staff=False)
    (archived,) = customer.records
    assert isinstance(archived, ArchivedRecord)
    assert archived.order.id == "166"
    assert (await history.page(102, staff=False)).records == ()
    assert (await history.page(200, staff=True, number="166")).records == (archived,)
    review = approval_files(tmp_path, target, digest)
    approval_digest = hashlib.sha256(review.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Attachment identity"):
        await approve(tmp_path, review, approval_digest, target)
    review.write_text(review.read_text().replace("false", "true"))
    await approve(tmp_path, review, hashlib.sha256(review.read_bytes()).hexdigest(), target)
    await require_active(db)


def approval_files(tmp_path, target, digest):
    _, ident = replay(target, digest)
    native = tmp_path / "native-review.json"
    native.write_text(
        json.dumps(
            {
                "rehearsal_digest": ident.hex(),
                "inventory": {
                    "unknown_owners": 3,
                    "wrong_group": 0,
                    "changed_groups": 0,
                    "unready": 0,
                },
            }
        )
    )
    review = tmp_path / "approval.json"
    review.write_text(
        json.dumps(
            {
                "version": "activate-business-v1",
                "export_digest": digest,
                "rehearsal_digest": ident.hex(),
                "native_comparison_digest": hashlib.sha256(native.read_bytes()).hexdigest(),
                "media_checked": False,
            }
        )
    )
    return review


async def test_activation_rechecks_all_business_rows_under_the_write_lock(tmp_path, monkeypatch):
    target, digest = await settled_candidate(tmp_path)
    review = approval_files(tmp_path, target, digest)
    review.write_text(review.read_text().replace("false", "true"))

    def concurrent_edit(path, original):
        checked = replay(path, original)
        with closing(sqlite3.connect(path)) as conn:
            changed = conn.execute("UPDATE content SET text='Unreviewed'").rowcount
            assert changed > 0
            conn.commit()
        return checked

    monkeypatch.setattr(activation, "replay", concurrent_edit)
    approval_digest = hashlib.sha256(review.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Candidate contents changed"):
        await approve(tmp_path, review, approval_digest, target)
    with closing(sqlite3.connect(target)) as conn:
        assert not conn.execute("SELECT 1 FROM migration_activation").fetchone()
        assert conn.execute("SELECT 1 FROM content WHERE text='Unreviewed'").fetchone()
    db = Database(target)
    with pytest.raises(RuntimeError, match="offline rehearsal"):
        await require_active(db)


def test_activation_cannot_read_an_arbitrary_approval_path(tmp_path):
    source = tmp_path / "different.json"
    source.write_text("untrusted", encoding="utf-8")
    with pytest.raises(ValueError, match="private rehearsal directory"):
        read_approval(tmp_path, source, "a" * 64)


async def test_offline_preview_restart_backup_and_duplicate_reminder_guard(tmp_path):
    payload = package()
    source, digest = export(tmp_path, payload)
    preview = await stage(tmp_path, source, digest, None)
    target = tmp_path / "candidate.sqlite"
    assert not target.exists()
    assert await stage(tmp_path, source, digest, target) == preview
    assert await stage(tmp_path, source, digest, target) == preview
    assert preview["subscription_instructions"] == 1
    assert preview["verified_orders"] == preview["applied_orders"] == 2
    assert preview["refunded_orders"] == 1
    assert (
        preview["pending_application"] == preview["manual_orders"] == preview["free_changes"] == 0
    )
    assert preview["excluded_stars"] == 1
    assert preview["trial_grants"] == 0
    assert preview["historical_orders"] == 3
    assert preview["unresolved_orders"] == 1
    assert preview["verified_minor"] == 24000
    assert preview["refunded_minor"] == 12000
    assert preview["cutover_allowed"] == 0
    assert preview["telegram_delivery_jobs"] == 0
    assert preview["support_messages"] == 3
    assert preview["media_recheck"] == 1
    assert preview["payment_receipts"] == 0
    assert preview["referral_reversals"] == 1
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    restored = tmp_path / "restore.sqlite"
    with sqlite3.connect(target) as db, sqlite3.connect(restored) as backup:
        db.backup(backup)
    db.close()
    backup.close()
    assert await stage(tmp_path, source, digest, restored) == preview
    database = Database(restored)
    with pytest.raises(RuntimeError, match="offline"):
        await require_active(database)
    async with database.connect() as conn:
        assert (await summary(conn, 102)).discount == 500
        async with conn.execute("SELECT first_seen_at FROM customers WHERE telegram_id=102") as cur:
            assert (await cur.fetchone())[0] is None
    assert len((await CatalogEntries(database).get("example")).periods) == 2
    assert {x.marker for x in await CatalogMarkers(database).read()} == {
        "Prior",
        "example",
        "example_old",
    }
    from sui_bot.faq.instructions import published

    assert await published(database) == {11: "Topic"}
    copy = ContentRepository(database)
    await copy.seed({"empty": RichText("wrong"), "missing": RichText("wrong")})
    assert (await copy.get("empty")).text == ""
    with pytest.raises(KeyError):
        await copy.get("missing")
    assert (await copy.get("answer")).entities[0].length == 4
    card = Target("primary", 1, 101, Kind.PAID, "example", "example", int(NOW.timestamp()) + 10)
    fake = SimpleNamespace(
        observe=AsyncMock(return_value=Observation(NOW, (card,), frozenset({101})))
    )
    assert not (await ReminderQueue(fake, database).read(Policy(), now=NOW)).rows


@pytest.mark.parametrize(
    "problem",
    [
        "bad_hash",
        "unproven",
        "future",
        "document",
        "incorrect_charge",
        "missing_page",
        "repeated_page",
        "external_page",
        "changed",
        "orphan",
        "alias",
        "sender",
        "amount",
        "restriction",
        "dates",
        "period",
        "url",
        "route",
        "media",
        "assignment",
        "ambiguous",
        "symlink",
    ],
)
async def test_reject_incomplete_or_conflicting_input_without_overwrite(tmp_path, problem):
    from sui_bot.catalog.markers.models import MarkerConflict

    payload = package()
    target = tmp_path / "stage.sqlite"
    if problem == "future":
        payload["orders"][0]["verified_at"] = "2099-01-01T00:00:00Z"
    if problem == "unproven":
        payload["orders"][0]["unresolved"] = True
    if problem == "incorrect_charge":
        payload["orders"][0]["verified_minor"] = 1
    if problem == "document":
        payload["copy_slots"].append({"key": "information.privacy.url", "text": "file:///invalid"})
    if problem == "missing_page":
        payload["instruction_pages"] = [12]
    if problem == "repeated_page":
        payload["instruction_pages"] = [11, 11]
    if problem == "external_page":
        payload["questions"][0]["url"] = "https://example.test/"
    if problem == "changed":
        await stage(tmp_path, *export(tmp_path, payload), target)
        payload["excluded_trials"] = 1
    if problem == "orphan":
        payload["bindings"][0]["inviter"] = 404
    if problem == "alias":
        payload["plans"].append(payload["plans"][0] | {"key": "other"})
    if problem == "sender":
        payload["tickets"][0]["messages"][0]["sender"] = 102
    if problem == "amount":
        payload["orders"][0]["refunded_minor"] = 20000
    if problem == "restriction":
        payload["restrictions"][0]["reason"] = ""
    if problem == "dates":
        payload["customers"][1]["last_seen"] = "2028-01-01T00:00:00Z"
    if problem == "period":
        payload["plans"][0]["periods"] = []
    if problem == "url":
        payload["proxies"][0]["value"]["url"] = "file:///not-allowed"
    if problem == "route":
        payload["routes"]["help"] = 1234
    if problem == "media":
        payload["media_bot_id"] = None
    if problem == "assignment":
        payload["sources"][0]["value"]["assignment"]["offer_keys"] = ["other"]
    if problem == "ambiguous":
        payload["orders"][0]["transaction"] = "pending"
    source, digest = export(tmp_path, payload)
    if problem == "symlink":
        target.symlink_to(source)
    before = target.read_bytes() if target.exists() else None
    with pytest.raises((ValueError, sqlite3.IntegrityError, MarkerConflict)):
        await stage(tmp_path, source, "0" * 64 if problem == "bad_hash" else digest, target)
    assert (target.read_bytes() if target.exists() else None) == before


def test_command_replay_and_redacted_failure(tmp_path, monkeypatch, capsys):
    import sys

    from sui_bot.cli import main

    source, digest = export(tmp_path, package())
    monkeypatch.chdir(tmp_path)
    target = tmp_path / "candidate.sqlite"
    base = ["--source", str(source), "--sha256", digest]
    for args in (
        ["export-schema"],
        ["inspect-export", *base],
        ["stage", *base, "--destination", str(target)],
    ):
        monkeypatch.setattr(sys, "argv", ["sui-bot", *args])
        main()
        doc = json.loads(capsys.readouterr().out)
        if args[0] == "export-schema":
            assert doc["title"] == "Package"
        else:
            assert doc["cutover_allowed"] == 0
            assert doc["excluded_stars"] == 1
    for path in ("../escape.sqlite", "alternate.sqlite", "nested/candidate.sqlite"):
        monkeypatch.setattr(sys, "argv", ["sui-bot", "stage", *base, "--destination", path])
        with pytest.raises(SystemExit):
            main()
        assert "only writes" in capsys.readouterr().err
        assert not Path(path).exists()
    monkeypatch.setattr(sys, "argv", ["sui-bot", "inspect-export", *base])
    source.write_text("invalid-private-body")
    with pytest.raises(SystemExit):
        main()
    error = capsys.readouterr().err
    assert "rejected" in error
    assert "invalid-private-body" not in error


async def test_replay_rejects_changed_business_rows_and_preserves_original(tmp_path):
    source, digest = export(tmp_path, package())
    target = tmp_path / "destination.sqlite"
    await stage(tmp_path, source, digest, target)
    conn = sqlite3.connect(target)
    with conn:
        conn.execute("UPDATE customers SET username='changed'")
    conn.close()
    with pytest.raises(ValueError, match="changed"):
        await stage(tmp_path, source, digest, target)


async def test_interrupted_staging_does_not_publish_or_replay_offline_work(tmp_path, monkeypatch):
    import asyncio

    from sui_bot.migration import content

    source, digest = export(tmp_path, package())
    target = tmp_path / "destination.sqlite"

    async def stop(_conn, _package):
        raise asyncio.CancelledError

    with monkeypatch.context() as override:
        override.setattr(content, "sources", stop)
        with pytest.raises(asyncio.CancelledError):
            await stage(tmp_path, source, digest, target)
        assert not target.exists()
    assert (await stage(tmp_path, source, digest, target))["trial_grants"] == 0


async def test_imported_delivery_marks_span_batches_and_only_renewed_client_returns(tmp_path):
    payload = package()
    mark = payload["reminder_marks"][0]
    clients = range(1, 131)
    payload["reminder_marks"] = [
        dict(mark, client=i, result="delivered" if i % 2 else "uncertain") for i in clients
    ]
    source, digest = export(tmp_path, payload)
    path = tmp_path / "reminders.sqlite"
    await stage(tmp_path, source, digest, path)

    async def pending(renewed):
        targets = tuple(
            Target(
                "primary", i, 101, Kind.PAID, "Renamed", "Other", mark["expiry"] + (i == renewed)
            )
            for i in clients
        )
        observed = Observation(NOW, targets, frozenset({101}))
        panel = SimpleNamespace(observe=AsyncMock(return_value=observed))
        return (await ReminderQueue(panel, Database(path)).read(Policy(), now=NOW)).rows

    assert not await pending(None)
    assert [row.target.client_id for row in await pending(130)] == [130]
