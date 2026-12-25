"""Opt-in conformance against an independently built local panel. No remote URLs."""

import base64
import json
import os
import secrets
import socket
import sqlite3
import ssl
import subprocess
import time
from pathlib import Path

import httpx
import pytest

from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.creation import NewClient, matches_created
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs

HOST = "127.0.0.1"
LINK = "vless://aaaaaaaa-bbbb-4000-8000-dddddddddddd@192.0.2.2:443?encryption=none#Example"


def available_port():
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def seed(database, settings, token):
    # Only the test fixture sees the throwaway panel store.
    with sqlite3.connect(database) as db:
        db.executemany("DELETE FROM settings WHERE key=?", [(key,) for key in settings])
        db.executemany("INSERT INTO settings (key,value) VALUES (?,?)", settings.items())
        db.execute("INSERT INTO tokens (token,expiry,user_id) VALUES (?,0,1)", (token,))
        db.execute("""INSERT INTO nodes (id,name,enable,config,
                    assignment_mode,agent_protocol,template_target_version)
                    VALUES (1,'Synthetic',1,CAST('{}' AS BLOB),'node',2,1)""")
        db.execute("""INSERT INTO node_groups (node_id,"group") VALUES (1,'Example')""")
        db.execute("""INSERT INTO node_groups (node_id,"group") VALUES (1,'Destination')""")
        db.executemany(
            """INSERT INTO clients (name,enable,config,inbounds,links,desc,"group",expiry,volume,
            created_at,up,down,online_at,total_up,total_down,auto_reset,reset_days,next_reset,
            remark,delay_start) VALUES (?,?,CAST('{}' AS BLOB),CAST('[]' AS BLOB),
            CAST(? AS BLOB),?,'Example',?,0,1,1,2,0,3,4,0,0,0,'',0)""",
            [
                (name, enabled, json.dumps([{"type": "external", "uri": LINK}]), desc, expiry)
                for name, enabled, desc, expiry in [
                    ("example", True, "TGID=101 PLAN=example", int(time.time()) + 600),
                    ("paused", False, "TGID=101 PLAN=example", 0),
                    ("old", False, "TGID=101 PLAN=example", 1),
                    ("unknown", True, "TGID=101 PLAN=unknown", 0),
                    ("missing", True, "", 0),
                ]
            ],
        )


@pytest.fixture(
    params=[False, True] if os.environ.get("SUI_TEST_CONDITIONAL") == "1" else [False],
    ids=lambda enabled: "conditional" if enabled else "original",
)
def local_panel(tmp_path, request):
    if not os.environ.get("SUI_TEST_BINARY"):
        pytest.skip("Set SUI_TEST_BINARY to a local panel build")
    binary = Path(os.environ["SUI_TEST_BINARY"]).resolve(strict=True)
    env = {"SUI_DB_FOLDER": str(tmp_path), "HOME": str(tmp_path), "PATH": os.defpath}
    port, sub = available_port(), available_port()
    assert port != sub
    cert, key = tmp_path / "test.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
            "-addext",
            f"subjectAltName=IP:{HOST}",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        capture_output=True,
    )
    token = tmp_path / "token"
    token.write_text(secrets.token_hex(24))
    subprocess.run(
        [binary, "setting", "-port", str(port)],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
    )
    base = f"https://{HOST}:{sub}/sub/"
    settings = {
        "webPath": "/app/",
        "subPath": "/sub/",
        "subURI": base,
        "maintenance": "true",
        "subEncode": "false",
    }
    for kind, number in [("web", port), ("sub", sub)]:
        settings.update(
            {
                kind + "Listen": HOST,
                kind + "Port": str(number),
                kind + "KeyFile": str(key),
                kind + "CertFile": str(cert),
            }
        )
    seed(tmp_path / "s-ui.db", settings, token.read_text())
    panel = NativePanelSettings(
        api_url=f"https://{HOST}:{port}/app/apiv2",
        token_file=token,
        conditional_client_writes=request.param,
    )
    with subprocess.Popen(
        [binary], cwd=tmp_path, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as process:
        try:
            for _ in range(120):
                assert process.poll() is None
                try:
                    with socket.create_connection((HOST, port), timeout=0.1):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail("Panel did not start")
            yield panel, ssl.create_default_context(cafile=str(cert)), base
        finally:
            process.terminate()
            try:
                process.wait(timeout=7)
            except subprocess.TimeoutExpired:
                process.kill()


async def test_real_native_contract(local_panel):
    settings, trust, base = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        assert len(await panel.clients()) == 5
        group = await panel.group_facts("Example")
        assert group.node_ids == (1,)
        assert group.ready
        assert (await panel.client(1)).total_down == 4
        policy = await panel.client_ip(1)
        assert policy is not None
        assert not policy.enabled
        assert policy.active_count is None
        assert (await panel.subscription_context()).base == base
        target = NewClient(
            name="sub_" + secrets.token_hex(16),
            desc="TGID=102 PLAN=example",
            group="Example",
            expiry=int(time.time()) + 86400,
            volume=10000,
            autoReset=False,
            resetDays=0,
            nextReset=0,
        )
        await panel.create_client(target)
        (added,) = [row for row in await panel.clients() if row.name == target.name]
        assert matches_created(await panel.client(added.id), target)
    async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
        links = SubscriptionURLs.from_native(base, "example")
        response = await http.get(links.happ)
        assert response.status_code == 200
        assert LINK in response.text or LINK.encode() in base64.b64decode(response.content)
        clash = await http.get(links.clash)
        assert clash.status_code == 200
        assert "proxies:" in clash.text
        assert (
            await http.get(SubscriptionURLs.from_native(base, "paused").happ)
        ).status_code == 400


async def confirm_purchase_twice(app):
    await app.text("/catalog")
    await app.click("offer_0")
    await app.click("purchase_0")
    replay = app.button_data("confirm")
    await app.click("confirm")
    await app.click("confirm", data=replay)


def assert_saved(actual, expected, previous):
    """Compare every field while checking the post-write revision separately."""
    if previous.guarded_write:
        assert previous.save_revision
        assert actual.save_revision
        assert actual.save_revision != previous.save_revision
        expected = expected.model_copy(update={"save_revision": actual.save_revision})
    assert actual == expected


async def issue_expired_trial(app, panel):
    """Issue a valid trial first so panel expiry cannot race the creation receipt."""
    import asyncio
    from datetime import UTC, datetime, timedelta

    from sui_bot.catalog.binding.maintenance import preserve
    from sui_bot.trials.issuance import TrialIssuance

    start = datetime.now(UTC) - timedelta(days=21)
    async with app.database.transaction() as conn:
        await conn.execute("UPDATE trial_settings SET duration_days=30, revision=revision+1")
    grant = await TrialIssuance(
        app.database,
        panel,
        panel.settings.key,
        app.settings.is_allowed_test_actor,
        clock=lambda: start,
    ).issue(1)
    original = await panel.client(grant.client_id)
    assert original.enable
    assert original.expiry == int(start.timestamp()) + 30 * 86400
    assert original.up == 0
    assert original.down == 0

    # Shorten only this unused fixture. A zero pair requests reset on the legacy route.
    expiry = int(start.timestamp()) + 10 * 86400
    edit = preserve(original, original.group).model_copy(update={"expiry": expiry, "reset": True})
    await panel.edit_access(edit)
    async with asyncio.timeout(10):
        while (ended := await panel.client(grant.client_id)).enable:
            await asyncio.sleep(0.1)
    expected = original.model_copy(update={"expiry": expiry, "enable": False})
    if panel.settings.conditional_client_writes:
        assert original.pause_version is None
        assert ended.pause_version
        assert not ended.quota_paused
        expected = expected.model_copy(update={"pause_version": ended.pause_version})
    assert_saved(ended, expected, original)
    return grant


@pytest.mark.parametrize("scenario", ["none", "retained", "expired", "refund"])
async def test_real_panel_and_composed_private_purchase(tmp_path, local_panel, scenario):
    from types import SimpleNamespace
    from uuid import UUID

    from sui_bot.orders.application.service import PaidPurchase
    from sui_bot.orders.application.worker import PaidPurchaseWorker
    from sui_bot.prototype.checkout import checkout_services
    from sui_bot.prototype.composition import compose
    from sui_bot.trials.issuance import TrialIssuance
    from tests.support.telegram_app import NOW, create_harness
    from tests.test_customer_checkout import Creator
    from tests.test_native_paid_application import fund
    from tests.test_payment_evidence import MERCHANT
    from tests.test_review_boundaries import FreshInvoice
    from tests.test_service_corrections import refund
    from tests.trial_fixtures import offer

    settings, trust, _ = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        app = await create_harness(tmp_path, panel=panel)
        db = app.database
        await offer(db, "example")
        async with db.transaction() as conn:
            await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example'")
        fake = Creator()
        fake.merchant_id = UUID(MERCHANT)
        payments = SimpleNamespace(client=fake, worker=SimpleNamespace(wake=lambda _: None))
        services = checkout_services(db, panel, payments, app.settings, "example_bot")
        app.dispatcher = compose(app.bot, db, app.settings, panel=panel, checkout=services)
        try:
            await app.text("/start")
            if scenario == "retained":
                issued = await TrialIssuance(
                    db, panel, settings.key, app.settings.is_allowed_test_actor
                ).issue(1)
            if scenario == "expired":
                issued = await issue_expired_trial(app, panel)
                original = await panel.client(issued.client_id)
                assert not original.enable
            await confirm_purchase_twice(app)
            assert len(fake.calls) == 1
            order = (await services.payments.active(1)).order
            await fund(
                SimpleNamespace(database=db, clock=SimpleNamespace(now=max(NOW, order.created_at))),
                order,
            )
            if scenario == "refund":
                await refund(db, order, max(NOW, order.created_at))
            for _ in range(2):
                await PaidPurchaseWorker(PaidPurchase(db, panel, settings.key)).apply_pending()
            saved = await services.payments.read(1, order.id)
            if scenario == "refund":
                assert saved.refunded_before_service
                assert saved.application is None
                second = FreshInvoice()
                fake.create = second.create
                await confirm_purchase_twice(app)
                assert len(second.calls) == 1
                assert (await services.payments.active(1)).order.id != order.id
                assert len(await panel.clients()) == 5
                return
            assert saved.application.client_id is not None
            if scenario == "retained":
                assert saved.application.client_id == issued.client_id
            if scenario == "expired":
                assert saved.application.client_id != issued.client_id
                assert await panel.client(issued.client_id) == original
            assert len(await panel.clients()) == (7 if scenario == "expired" else 6)
            await app.text("/subscriptions")
            if scenario == "expired":
                # Stable native ID ordering keeps the expired trial visible first.
                assert (await app.view()).state.params["client_id"] == issued.client_id
                assert "Тестовый доступ" in app.card_text(focused=True)
                await app.click("next")
            assert (await app.view()).state.params["client_id"] == saved.application.client_id
            assert "Synthetic example" in app.card_text(focused=True)
        finally:
            await app.bot.session.close()


async def test_real_renew_manual_paid_card_preserves_link_and_counters(tmp_path, local_panel):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from sui_bot.orders.access.apply import AccessWorker
    from sui_bot.orders.access.review import AccessReviews, Choice
    from sui_bot.orders.models import OrderKind
    from sui_bot.storage.database import Database
    from sui_bot.storage.migrations import migrate
    from sui_bot.users.models import TelegramIdentity
    from sui_bot.users.repository import CustomerRepository
    from tests.test_access_lifecycle import frame
    from tests.test_native_paid_application import fund
    from tests.trial_fixtures import offer

    settings, trust, base = local_panel
    db = Database(tmp_path / "local.sqlite")
    await migrate(db)
    await offer(db, "example")
    now = datetime.now(UTC)
    await CustomerRepository(db).observe(
        TelegramIdentity(telegram_id=101, first_name="Example", username=None), now
    )
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example'")
        await conn.execute(
            "UPDATE catalog_periods SET quota_bytes=NULL,auto_reset=0,reset_days=NULL"
        )
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        review = AccessReviews(db, panel, settings.key, lambda actor: actor == 101)
        before = await panel.client(1)
        origin = await frame(db, now, actor=101)
        key, _ = await review.prepare(
            origin, Choice(kind=OrderKind.RENEW, client_id=1, offer="example", period="period"), now
        )
        order = await review.confirm(await frame(db, now, origin.token, 101), key, now)
        await fund(SimpleNamespace(database=db, clock=SimpleNamespace(now=now)), order)
        for _ in range(2):
            await AccessWorker(db, panel, settings.key).scan()
        after = await panel.client(1)
        assert before.name == after.name
        assert after.expiry == before.expiry + 30 * 86400
        assert (after.up, after.down, after.total_up, after.total_down) == (1, 2, 3, 4)
        async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
            response = await http.get(SubscriptionURLs.from_native(base, after.name).happ)
            assert response.status_code == 200
            assert LINK in response.text or LINK.encode() in base64.b64decode(response.content)

        # The request is an observation, not a commercial mutation. Preserve
        # its timestamp through the correction while verifying every other field.
        observed = await panel.client(1)
        if observed.subscription_fetches is not None:
            assert observed.subscription_fetches["happ"] > 0
            assert {
                key: value for key, value in observed.subscription_fetches.items() if key != "happ"
            } == {
                key: value
                for key, value in (after.subscription_fetches or {}).items()
                if key != "happ"
            }

        from sui_bot.orders.access.reversal import Corrections
        from tests.test_service_corrections import refund, state

        await refund(db, order, now)
        for _ in range(2):
            await Corrections(db, panel, settings.key).scan()
        assert await state(db, order) == "corrected"
        restored = await panel.client(1)
        expected = before.model_copy(update={"subscription_fetches": observed.subscription_fetches})
        assert_saved(restored, expected, after)
        async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
            response = await http.get(SubscriptionURLs.from_native(base, restored.name).happ)
            assert response.status_code == 200


async def test_real_native_group_move(tmp_path, local_panel):
    from sui_bot.catalog.binding.maintenance import Maintenance
    from sui_bot.catalog.binding.transfers import Transfers
    from sui_bot.storage.database import Database
    from sui_bot.storage.migrations import migrate
    from tests.test_catalog_transfers import frame, phases
    from tests.trial_fixtures import NOW, offer

    settings, trust, base = local_panel
    db = Database(tmp_path / "local.sqlite")
    await migrate(db)
    await offer(db, "example")
    # Client four has PLAN=unknown, now a second published offer in the same group.
    await offer(db, "unknown", position=1)
    async with db.transaction() as conn:
        await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example'")
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        service = Transfers(db, panel, settings.key)
        before = [await panel.client(i) for i in range(1, 6)]
        plan, *_ = await service.inventory("example", 2, "Destination")
        assert plan.affected == 3
        assert plan.unsafe == 0
        await service.approve(await frame(db, plan), plan, NOW)
        for _ in range(2):
            await Maintenance(db, panel, settings.key).scan()
        assert await phases(db) == ["done"] * 3
        for card in before:
            current = await panel.client(card.id)
            if card.id <= 3:
                expected = card.model_copy(update={"group": "Destination"})
                if card.guarded_write and not card.enable:
                    # The group move changes the seeded assignment generation.
                    assert card.pause_version
                    assert current.pause_version
                    assert current.pause_version != card.pause_version
                    assert await panel.client(card.id) == current
                    expected = expected.model_copy(update={"pause_version": current.pause_version})
                assert_saved(current, expected, card)
            else:
                assert current == card
        async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
            response = await http.get(SubscriptionURLs.from_native(base, before[0].name).happ)
            assert LINK in response.text or LINK.encode() in base64.b64decode(response.content)


def panel_image(path):
    """Fingerprint only a throwaway fixture owned by this test."""
    import hashlib
    from contextlib import closing

    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        schema = tuple(
            db.execute("SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name")
        )
        clients = tuple(db.execute("SELECT * FROM clients ORDER BY id"))
        return tuple(
            hashlib.sha256(repr(section).encode()).hexdigest() for section in (schema, clients)
        )


async def test_migration_and_native_identity_unchanged(tmp_path, local_panel, monkeypatch):
    from sui_bot.catalog.markers.repository import CatalogMarkers
    from sui_bot.migration.audit import audit
    from sui_bot.migration.stage import stage
    from sui_bot.storage.database import Database
    from sui_bot.subscriptions.reading import PaidSubscriptions, SubscriptionUnavailable
    from tests.test_migration_rehearsal import export, package

    settings, trust, base = local_panel
    destination = tmp_path / "candidate.sqlite"
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        data = package()
        data["plans"][0]["group"] = (await panel.group_facts("Example")).model_dump(mode="json")
        before = panel_image(tmp_path / "s-ui.db")
        initial = await panel.clients()
        source, digest = export(tmp_path, data)
        report = await stage(tmp_path, source, digest, destination)
        assert report == await stage(tmp_path, source, digest, destination)
        db = Database(destination)
        check = await audit(db, panel, settings.key)
        assert (check.clients, check.managed, check.unmatched) == (5, 3, 2)
        assert (
            check.unknown_owners == check.wrong_group == check.changed_groups == check.unready == 0
        )
        markers = await CatalogMarkers(db).read()
        access = PaidSubscriptions(panel, {m.marker: m.offer_key for m in markers})
        assert len(await access.list(101)) == 3
        with pytest.raises(SubscriptionUnavailable):
            await access.get(102, 1)
        client = (await access.get(101, 1)).client
        assert client.name == "example"
        assert client.id == 1
        assert await panel.clients() == initial
        links = SubscriptionURLs.from_native((await panel.subscription_context()).base, client.name)
        assert links == SubscriptionURLs.from_native(base, "example")
        async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
            assert (await http.get(links.happ)).status_code == 200
            assert (await http.get(links.clash)).status_code == 200
        from sui_bot.config import Settings
        from sui_bot.migration import inspection

        config = Settings(
            panel=settings,
            database=destination,
            content_file=tmp_path / "unused",
            telegram={
                "expected_bot_id": 1,
                "administrators": [1],
                "token_file": tmp_path / "unused",
            },
        )
        settings.token_file.chmod(0o600)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(inspection, "load_settings", lambda _: config)
        monkeypatch.setattr(
            inspection,
            "NativePanelClient",
            lambda cfg: NativePanelClient(cfg, transport=httpx.AsyncHTTPTransport(verify=trust)),
        )
        snapshot = destination.read_bytes()
        result = await inspection.inspect_candidate(tmp_path / "unused")
        assert result["links"] == {
            "eligible": 3,
            "differences": 0,
            "preserved_rows": 3,
            "marked_rows": 0,
            "coincident_rows": 0,
            "unapproved_source_ids": (8,),
        }
        from sui_bot.external_sources.trust import SourceTrust

        feed = data["sources"][0]["value"]["source_url"]
        config = config.model_copy(update={"source_trust": SourceTrust(native_feeds=(feed,))})
        approved = await inspection.inspect_candidate(tmp_path / "unused")
        assert approved["links"] == {
            **result["links"],
            "differences": 1,
            "unapproved_source_ids": (),
        }
        assert feed not in repr(approved)
        assert not result["cutover_allowed"]
        assert LINK not in repr(result)
        assert destination.read_bytes() == snapshot
        assert panel_image(tmp_path / "s-ui.db") == before


async def test_release_startup_restart_and_real_dispatch(local_panel, tmp_path, monkeypatch):
    import asyncio
    from datetime import UTC, datetime

    from aiogram import Bot, Dispatcher
    from aiogram.types import Chat, Message, Update, User, WebhookInfo

    from sui_bot.prototype import runtime
    from sui_bot.service import ownership
    from tests.support.telegram_app import LocalSession
    from tests.test_service import configuration

    panel, trust, _ = local_panel
    identity = 100_000_000 + os.getpid()
    config = configuration(
        tmp_path, monkeypatch, panel.api_url, panel.token_file, identity=identity
    )
    if panel.conditional_client_writes:
        config.write_text(
            config.read_text().replace("[panel]", "[panel]\nconditional_client_writes=true")
        )
    db = tmp_path / "customer.sqlite"
    sessions = []

    class Session(LocalSession):
        async def make_request(self, bot, method, timeout=None):
            if method.__api_method__ == "getWebhookInfo":
                return WebhookInfo(url="", has_custom_certificate=False, pending_update_count=0)
            result = await super().make_request(bot, method, timeout)
            if method.__api_method__ == "getMe":
                return result.model_copy(update={"username": "example_bot", "id": identity})
            return result

    def telegram(token):
        session = Session()
        sessions.append(session)
        return Bot(token, session=session)

    async def intake(self, bot, **kw):
        assert "message" in kw["allowed_updates"]
        assert "callback_query" in kw["allowed_updates"]
        with pytest.raises(RuntimeError), ownership(db, identity):
            pytest.fail()
        await self.emit_startup(bot=bot)
        try:
            actor = User(id=20, is_bot=False, first_name="Visitor")
            message = Message(
                message_id=5,
                date=datetime.now(UTC),
                from_user=actor,
                chat=Chat(id=20, type="private"),
                text="/start",
            )
            await self.feed_update(
                bot, Update(update_id=len(sessions) * 100_000 - 1, message=message)
            )
            assert all(
                "прототип" not in (getattr(m, "text", None) or "") for m in bot.session.calls
            )
            assert any(
                m.__api_method__ == "sendMessage" and m.chat_id == 20 for m in bot.session.calls
            )
            if os.environ.get("SUI_SOAK_SECONDS"):
                from tests.stand.soak import exercise

                await exercise(self, bot, message, db, len(sessions))
        finally:
            await self.emit_shutdown(bot=bot)

    monkeypatch.setattr(runtime, "Bot", telegram)
    monkeypatch.setattr(Dispatcher, "start_polling", intake)
    monkeypatch.setattr(
        runtime,
        "NativePanelClient",
        lambda settings: NativePanelClient(
            settings, transport=httpx.AsyncHTTPTransport(verify=trust)
        ),
    )
    initial = asyncio.all_tasks()
    for _ in range(2):
        await runtime.serve(config)
        db.chmod(0o600)
        await asyncio.sleep(0)
        assert not {t.get_name() for t in asyncio.all_tasks() - initial}
    assert len(sessions) == 2


async def test_real_native_bulk_keeps_manual_links_and_ignores_submitted_links(local_panel):
    from sui_bot.catalog.binding.maintenance import preserve
    from sui_bot.integrations.panel.native.client import EDITABLE_TRIALS

    settings, trust, _ = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        before = await panel.linked_client(1)
        assert before.links == [{"type": "external", "uri": LINK}]
        assert LINK not in repr(before)
        card = await panel._client(1, EDITABLE_TRIALS)
        wire = preserve(card, card.group).wire(card)
        wire["links"] = [{"type": "external", "uri": LINK + "2", "remark": "bot_external_source:8"}]
        await panel._save_client("editbulk", [wire])
        assert await panel.linked_client(1) == before


@pytest.mark.parametrize(
    "client_id,price,charge",
    [(1, 10000, 0), (1, 13000, 100), (1, 9000, None), (2, 12000, 12000), (3, 12000, 12000)],
)
async def test_real_native_change_and_replay(tmp_path, local_panel, client_id, price, charge):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from sui_bot.orders.access.apply import AccessWorker
    from sui_bot.orders.access.review import AccessReviews, Choice
    from sui_bot.orders.application.models import ApplicationUnavailable
    from sui_bot.orders.models import OrderKind
    from sui_bot.storage.database import Database
    from sui_bot.storage.migrations import migrate
    from sui_bot.users.models import TelegramIdentity
    from sui_bot.users.repository import CustomerRepository
    from tests.test_access_lifecycle import frame
    from tests.test_native_paid_application import fund
    from tests.trial_fixtures import offer

    settings, trust, base = local_panel
    db = Database(tmp_path / "change.sqlite")
    await migrate(db)
    await offer(db, "example")
    await offer(db, "second", price=price)
    now = datetime.now(UTC)
    await CustomerRepository(db).observe(
        TelegramIdentity(telegram_id=101, first_name="Example", username=None), now
    )
    async with db.transaction() as conn:
        await conn.execute(
            "UPDATE catalog_native_group_bindings SET group_name="
            "CASE offer_key WHEN 'example' THEN 'Example' ELSE 'Destination' END"
        )
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        review = AccessReviews(db, panel, settings.key, lambda actor: actor == 101)
        before = await panel.linked_client(client_id)
        origin = await frame(db, now, actor=101)
        full = before.expiry <= int(now.timestamp())
        choice = Choice(
            kind=OrderKind.CHANGE,
            client_id=client_id,
            offer="second",
            period="period" if full else None,
        )
        legacy_pause = client_id in (2, 3) and not settings.conditional_client_writes
        if client_id in (2, 3):
            assert not before.enable
            observed = await panel.client(client_id)
            assert bool(observed.pause_version) == settings.conditional_client_writes
            assert bool(observed.save_revision) == settings.conditional_client_writes
        if charge is None or legacy_pause:
            with pytest.raises(ApplicationUnavailable):
                await review.prepare(origin, choice, now)
            assert await panel.linked_client(client_id) == before
            async with (
                db.connect() as conn,
                conn.execute("SELECT COUNT(*) FROM commercial_orders") as cursor,
            ):
                assert (await cursor.fetchone())[0] == 0
            return
        key, plan = await review.prepare(origin, choice, now)
        assert plan.snapshot.charge.amount_minor == charge
        view = await frame(db, now, origin.token, 101)
        order = await review.confirm(view, key, now)
        assert await review.confirm(view, key, now) == order
        if charge:
            await fund(SimpleNamespace(database=db, clock=SimpleNamespace(now=now)), order)
        worker = AccessWorker(db, panel, settings.key, lambda: now)
        await worker.scan()
        after = await panel.linked_client(client_id)
        await worker.scan()
        assert await panel.linked_client(client_id) == after
        assert (after.id, after.created_at, after.name, after.links) == (
            before.id,
            before.created_at,
            before.name,
            before.links,
        )
        assert after.group == "Destination"
        assert "PLAN=second" in after.desc
        assert after.enable
        assert after.expiry == (int(now.timestamp()) + 30 * 86400 if full else before.expiry)
        expected = (0, 0, 4, 6) if full else (1, 2, 3, 4)
        observed = (after.up, after.down, after.total_up, after.total_down)
        assert observed == expected
        async with httpx.AsyncClient(verify=trust, trust_env=False) as http:
            urls = SubscriptionURLs.from_native(base, before.name)
            assert (await http.get(urls.happ)).status_code == 200
            assert (await http.get(urls.clash)).status_code == 200


async def test_real_native_converter_reads_only_approved_disposable_feed(
    local_panel, unused_tcp_port
):
    from aiohttp import web

    from sui_bot.external_sources.fetch import SourceFetchError
    from sui_bot.external_sources.trust import SourceTrust

    settings, trust, _ = local_panel
    calls = []

    async def feed(request):
        calls.append(request.path)
        return web.Response(text=LINK)

    app = web.Application()
    app.router.add_get("/sample", feed)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, HOST, unused_tcp_port).start()
        url = f"http://{HOST}:{unused_tcp_port}/sample"
        policy = SourceTrust(native_feeds=(url,))
        async with NativePanelClient(
            settings, transport=httpx.AsyncHTTPTransport(verify=trust)
        ) as panel:
            before = await panel.clients()
            validate = policy.validator(panel.check_external_subscription)
            with pytest.raises(SourceFetchError):
                await validate(url + "?other")
            assert not calls
            assert await validate(url) == 1
            assert calls == ["/sample"]
            assert await panel.clients() == before
    finally:
        await runner.cleanup()
