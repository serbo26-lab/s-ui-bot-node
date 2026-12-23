"""Rehearse the source adapter on an invented, detached legacy database."""

import hashlib
import json
import sqlite3
from contextlib import closing

from sui_bot.migration.exchange import Package
from sui_bot.migration.hotfix166 import extract
from sui_bot.migration.stage import stage
from tests.test_hotfix166_export import SCHEMA as PAYMENTS
from tests.test_migration_rehearsal import package
from tests.trial_fixtures import NOW

SCHEMA = (
    PAYMENTS
    + """
CREATE TABLE bot_analytics_users(
    user_id,username,first_name,first_seen_at,last_seen_at,last_activity_at,
    is_unreachable,unreachable_at
);
CREATE TABLE referrals(id,referred_user_id,referrer_user_id,created_at,status,qualifying_payment_id,
qualified_at);
CREATE TABLE bot_user_blocks(user_id,is_active,blocked_by,blocked_at,unblocked_by,unblocked_at,
reason,updated_at);
CREATE TABLE bot_user_block_events(id,user_id,event_type,actor_id,reason,created_at);
CREATE TABLE telegram_proxies(id,sort_order,title,url,enabled,public_access,created_at,updated_at);
CREATE TABLE external_sources(id,deleted,source_json,tariff_keys_json,name,kind,enabled,source_url,
trial,checked_at,check_ok,created_at,updated_at);
CREATE TABLE support_tickets(id,user_id,username,status,waiting_for,subject,created_at,updated_at,
closed_at,last_user_reopen_at);
CREATE TABLE support_messages(id,ticket_id,sender_user_id,sender_role,message_text,content_type,
file_id,file_name,mime_type,created_at,is_note);
CREATE TABLE app_settings(key,value);
CREATE TABLE tariff_overrides(key, main_inbounds_enabled, sui_inbounds);
CREATE TABLE user_faq_sections(id,parent_id,sort_order,title,body,body_entities_json,url,enabled,
created_at,updated_at);
CREATE TABLE user_faq_routes(route_key,section_id);
CREATE TABLE reminder_runs_v2(id,run_at,summary_json);
CREATE TABLE reminder_deliveries_v2(id,last_attempt_at,user_id,client_id,client_name,expiry_at,
reminder_stage,subscription_type,delivery_status,sent_at,attempts,error_text);
CREATE TABLE trials(user_id);
"""
)


async def test_whole_source_preserves_faq_album_and_reminder_archive(tmp_path):
    source = tmp_path / "source.sqlite"
    stamp = NOW.timestamp()
    with closing(sqlite3.connect(source)) as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO bot_analytics_users VALUES(101,NULL,'Example',?,?,?,0,NULL)",
            (stamp, stamp, stamp),
        )
        conn.execute(
            "INSERT INTO user_faq_sections VALUES(11,NULL,0,'Topic','Bold',?, '',1,?,?)",
            (json.dumps([{"type": "bold", "offset": 0, "length": 4}]), stamp, stamp),
        )
        conn.execute("INSERT INTO user_faq_routes VALUES('help',11)")
        conn.execute(
            "INSERT INTO support_tickets VALUES(123,101,NULL,'closed','closed',NULL,?,?,?,NULL)",
            (stamp, stamp, stamp),
        )
        parts = json.dumps(
            [
                {"type": "photo", "file_id": "first-invented"},
                {"type": "photo", "file_id": "second-invented"},
            ]
        )
        conn.execute(
            "INSERT INTO support_messages VALUES(1,123,101,'user','Album','media_group',"
            "?,NULL,NULL,?,0)",
            (parts, stamp),
        )
        conn.execute("INSERT INTO reminder_runs_v2 VALUES(1,?,?)", (stamp, '{"failed":1}'))
        conn.execute(
            "INSERT INTO reminder_deliveries_v2 VALUES(1,?,101,1,'Example',1,'expired','paid',"
            "'failed',NULL,2,'synthetic-error')",
            (stamp,),
        )
        conn.commit()
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    settings = Package.model_validate_json(
        json.dumps(package() | {"orders": [], "unmapped": {}, "restrictions": [], "bindings": []})
    )
    converted = extract(source, original, settings)
    assert converted.questions[0].parent == 0
    assert len(converted.tickets[0].messages[0].album) == 2
    assert converted.reminder_archive[1].payload["error_text"] == "synthetic-error"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == original
    output = tmp_path / "export.json"
    output.write_text(converted.model_dump_json(), encoding="utf-8")
    report = await stage(tmp_path, output, hashlib.sha256(output.read_bytes()).hexdigest(), None)
    assert report["support_messages"] == 1
    assert report["historical_reminder_events"] == 2


async def test_staged_attempt_retains_its_method_without_authorizing_payment(tmp_path):
    source = tmp_path / "source.sqlite"
    stamp = NOW.timestamp()
    with closing(sqlite3.connect(source)) as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "INSERT INTO bot_analytics_users VALUES(101,NULL,'Example',?,?,?,0,NULL)",
            (stamp, stamp, stamp),
        )
        conn.execute(
            "INSERT INTO payments VALUES(1,101,'buy','prior',NULL,'platega','xyz',"
            "'pending','PENDING','pending',46,0,'RUB',?,NULL)",
            (stamp,),
        )
        conn.execute(
            "INSERT INTO payment_events VALUES(1,1,'legacy','retry_pending','{}',?,NULL,'system')",
            (stamp,),
        )
        conn.commit()
    mapping = package() | {"orders": [], "unmapped": {}, "restrictions": [], "bindings": []}
    settings = Package.model_validate_json(json.dumps(mapping | {"instruction_pages": []}))
    converted = extract(source, hashlib.sha256(source.read_bytes()).hexdigest(), settings)
    output = tmp_path / "export.json"
    output.write_text(converted.model_dump_json(), encoding="utf-8")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    candidate = tmp_path / "candidate.sqlite"
    report = await stage(tmp_path, output, digest, candidate)
    assert report["unresolved_orders"] == 1
    assert report["verified_orders"] == 0
    assert report["payment_receipts"] == 0
    assert await stage(tmp_path, output, digest, candidate) == report
    with closing(sqlite3.connect(candidate)) as conn:
        (raw,) = conn.execute("SELECT record FROM historical_orders WHERE id='1'").fetchone()
    saved = json.loads(raw)
    assert saved["events"][0]["payment_method"] == "legacy"
    assert saved["method"] is None
