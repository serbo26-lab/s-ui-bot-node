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
        db.executemany(
            """INSERT INTO clients (name,enable,config,inbounds,links,desc,"group",expiry,volume,
            created_at,up,down,online_at,total_up,total_down,auto_reset,reset_days,next_reset,
            remark,delay_start) VALUES (?,?,CAST('{}' AS BLOB),CAST('[]' AS BLOB),
            CAST(? AS BLOB),?,'Example',?,0,1,1,2,0,3,4,0,0,0,'',0)""",
            [
                (name, enabled, json.dumps([{"type": "external", "uri": LINK}]), desc, expiry)
                for name, enabled, desc, expiry in [
                    ("example", True, "TGID=101 PLAN=example", 0),
                    ("paused", False, "TGID=101 PLAN=example", 0),
                    ("old", False, "TGID=101 PLAN=example", 1),
                    ("unknown", True, "TGID=101 PLAN=unknown", 0),
                    ("missing", True, "", 0),
                ]
            ],
        )


@pytest.fixture
def local_panel(tmp_path):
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
    panel = NativePanelSettings(api_url=f"https://{HOST}:{port}/app/apiv2", token_file=token)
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
        assert (await panel.client(1)).total_down == 4
        assert await panel.subscription_base() == base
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
        assert clash.status_code == 200 and "proxies:" in clash.text
        assert (
            await http.get(SubscriptionURLs.from_native(base, "paused").happ)
        ).status_code == 400
