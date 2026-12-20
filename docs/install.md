# Install the Telegram bot on Linux

[English](install.md) | [Русский](install.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

- [1. Choose what to run](#topic-1)
- [2. Prepare accounts and files](#topic-2)
- [3. Build and install the wheel](#topic-3)
- [4. Start offline](#topic-4)
- [5. Prepare a single poller](#topic-5)
- [6. Verify before opening sales](#topic-6)
<!-- /contents -->

> **Schema 69.** The [referral correction](https://github.com/serbo26-lab/s-ui-bot-node/pull/109) changes the rules for new awards. Keep a verified snapshot and the previous application together before migrating from 68. To roll back, restore both. Never open the upgraded database with the old wheel.

Use one polling process, one private SQLite database and a dedicated Telegram identity. This guide targets bot 0.1.0, schema 69, Python 3.14.10 and the [matching panel and web interface](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.md). Follow it on an empty Debian 13 amd64 machine with systemd. The wheel and offline migration can be checked without an external account. Starting either poller has real effects.

<a id="topic-1"></a>

## 1. Choose what to run

| Purpose | Command | Required resources and consequences |
|---|---|---|
| Offline preparation | `sui-bot initialize` | Valid TOML, writable database, content file. Migrates, checks activation, synchronizes text, initializes monitoring. No polling, panel reads or merchant requests |
| Text upgrade report | `sui-bot sync-content` | Same writes plus a JSON report. Back up first |
| Limited Telegram intake | `python -m sui_bot.prototype` | Separate test token, expected ID, matching `SUI_BOT_TEST_BOT_ID`. Administrators plus optional `test_users`. Panel and provider can be omitted |
| Service | `sui-bot serve` | Real Telegram identity, administrators, panel and Platega credentials. No test variable or participants. Ordinary customers can interact privately |

> **A test poller is live.** It sends Telegram messages. Even without integrations it can fetch stored public HTTPS sources. With the panel alone it can apply previously funded orders, reconcile rights and edit clients. Enabling conditional writes can prune trials and remove unapproved managed links. With provider settings it can process financial events. Isolate outbound access and start from disposable data. Never point a second poller at a working identity. Local ownership locks cover one Linux network namespace only.

<a id="topic-2"></a>

## 2. Prepare accounts and files

Start with local preparation. No external credentials are needed until step 5.

As root in `/` verify the account and directories below are unused. If any already exist follow [upgrades and recovery](operations.md). The example installs uv via a dedicated system Python environment, then lets uv provide Python 3.14. Confirm the trusted package source and version before installation. Reserve space for both environments, two code versions, SQLite, WAL, rehearsal and backups.

```bash
cd /
set -euo pipefail
apt-get update
apt-get install ca-certificates curl jq git python3-venv sqlite3 unzip
if id sui-bot >/dev/null 2>&1; then exit 1; fi
for dir in /opt/sui-tools /opt/sui-bot /etc/s-ui-node-bot /var/lib/sui-bot; do
  test ! -e "$dir"
done
umask 022
python3 -m venv /opt/sui-tools
/opt/sui-tools/bin/pip install uv==0.13.9
useradd --system --user-group --home-dir /var/lib/sui-bot --no-create-home --shell /usr/sbin/nologin sui-bot
install -d -o sui-bot -g sui-bot -m 0700 /opt/sui-bot /etc/s-ui-node-bot /var/lib/sui-bot
cd /opt/sui-bot
runuser -u sui-bot -- env HOME=/var/lib/sui-bot /bin/bash --noprofile --norc
```

<a id="topic-3"></a>

## 3. Build and install the wheel

Continue inside that service-user shell in `/opt/sui-bot`. Use an authenticated checkout if needed. Keep repository credentials outside the installation. Use a clean source tree and the committed dependency lock. Do not copy a virtual environment between machines.

```bash
set -euo pipefail
umask 077
export PATH="/opt/sui-tools/bin:$PATH"
cd /opt/sui-bot
uv python install 3.14.10
git clone --no-checkout https://github.com/serbo26-lab/s-ui-bot-node.git app
cd app
git switch --detach 1cfbc205caef4b4ec49939fe7fb3ad2083c63537
changes=$(git status --porcelain) || exit 1
test -z "$changes" || exit 1
echo 'a904409a7086a93ea4277378cd2597ca5a5167b8c4234321ac6e3e6b11e21e50  uv.lock' | sha256sum --strict -c -
uv sync --frozen --no-dev --no-install-project --python 3.14.10
uv build --wheel --out-dir dist
sha256sum dist/*.whl
```

Alternatively skip the final two commands and download the wheel from [CI on main](https://github.com/serbo26-lab/s-ui-bot-node/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush). Find the successful run for this exact commit. With GitHub CLI, run `gh run list --repo serbo26-lab/s-ui-bot-node --workflow ci.yml --commit "$(git rev-parse HEAD)" --event push --status success --json databaseId,url,headSha` in the pinned checkout. Open the returned URL, match the full SHA and select `s-ui-node-bot-` followed by that SHA under Artifacts. The checked ZIP expires on 2027-03-20 UTC. CI used Python 3.14.11 and uv 0.13.14. The offline recovery example uses Python 3.14.10 and uv 0.13.9. For this download verify SHA-256 `ac659566b67d0760c9efd0f8770a54c5105179efca35345058c737b2ee6a58e1`, unpack into a new `dist` directory, run `(cd dist && sha256sum --strict -c SHA256SUMS)` and `cmp uv.lock dist/uv.lock`. The reviewed wheel digest is `15d6fddff51fbdecbcc9e386d70650cda6c379ecb18dd8b658bb01e3b70b86eb`. If the artifact expired, use the build above. Keep the provenance and digest of your own build. Stop on any unexplained difference.

```bash
uv pip install --no-deps dist/*.whl
uv pip check
.venv/bin/python -V
.venv/bin/sui-bot --help
.venv/bin/python - <<'PY'
from importlib.resources import files
from pathlib import Path
assert files("sui_bot").joinpath("resources/ru.json").read_bytes() == Path("resources/prototype.ru.json").read_bytes()
PY
```

<a id="topic-4"></a>

## 4. Start offline

As `sui-bot` in `/opt/sui-bot/app` expect Python 3.14, a working help screen and no dependency or resource mismatches. Create `/etc/s-ui-node-bot/service.toml` using a private editor with `umask 077`. The following complete configuration uses invented values. For offline use the referenced token files can be absent. Create the files before polling. Replace both IDs, URL, contact details and paths to match the deployment. Omit optional tables you do not need. Set `SUI_BOT_CONFIG_DIRECTORY` before importing the package only if moving the trusted configuration directory.

```toml
database = "/var/lib/sui-bot/state.sqlite"
content_file = "/opt/sui-bot/app/resources/prototype.ru.json"
timezone = "Europe/Moscow"

[telegram]
expected_bot_id = 123456789
administrators = [987654321]
token_file = "/etc/s-ui-node-bot/telegram"

[panel]
key = "primary"
api_url = "https://panel.example.test:2095/app/apiv2"
token_file = "/etc/s-ui-node-bot/panel"
timeout_seconds = 15
conditional_client_writes = false

[payments.provider]
api_url = "https://api.platega.io/"
merchant_id_file = "/etc/s-ui-node-bot/merchant"
secret_file = "/etc/s-ui-node-bot/provider"
timeout_seconds = 15

[payments.worker]
interval_seconds = 5
batch_size = 8
wake_limit = 256

[payments.http]
bind_host = "127.0.0.1"
port = 18766
path = "/payments/platega"
request_timeout_seconds = 20
max_inflight = 16
busy_timeout_ms = 3000

[source_trust]
native_feeds = []
local_downloads = []

[public_contacts]
email = "help@example.test"
```

| Item | Validation and effect |
|---|---|
| Root | Absolute database and seed paths. Valid IANA time zone for dates, reports and reminders. Unknown configuration fields are rejected |
| `telegram` | Positive integer IDs, at least one administrator. The token must match the expected ID. Use a separate TOML for the test profile |
| `panel` | Stable local key, HTTPS root ending in `/apiv2` including the web path, no query or credentials. Timeout over 0 and at most 60 seconds. Keep ordinary writes until [conditional support](panel-contract.md) is verified |
| `payments.provider` | HTTPS root, no query. Merchant UUID and printable secret of 1–1024 non-space ASCII characters in separate files. Timeout over 0 and at most 60 seconds |
| `payments.worker` | Recheck every 1–60 seconds, batch 2–32, wake limit 1–4096. Omitting the table retains defaults |
| `payments.http` | Optional. A service requires loopback, port 1–65535 and an absolute route such as the one above. Timeout over 0 and at most 25 seconds, 1–64 simultaneous requests, database wait 1–5000 ms strictly shorter than the timeout. See [Platega](payments.md) |
| `source_trust` | Two independent URL lists, up to 64 entries each. `local_downloads` permits listed HTTP downloads. `native_feeds` permits delegation to the panel. Review [external sources](external-sources.md) before enabling conditional writes |
| `public_contacts` | Optional public email and/or `telegram_username` without `@`, 5–32 ASCII word characters starting with a letter. Never infer contacts from staff IDs |

Run on an **empty** database path. For upgrades first follow [stock text migration](stock-upgrade.md). Both commands below can write to SQLite. The expected results are schema 69 for the pinned wheel, `ok`, no foreign key errors, a nonzero text count and no unexpected upgrades on the second pass. On failure preserve the files, check ownership, clock, TOML types and seed, and stop if a migration checksum or activation record differs.

```bash
cd /opt/sui-bot/app
umask 077
cfg=/etc/s-ui-node-bot/service.toml
chmod 0600 "$cfg"
.venv/bin/sui-bot initialize --config "$cfg"
.venv/bin/sui-bot sync-content --config "$cfg"
db=/var/lib/sui-bot/state.sqlite
test -s "$db"
integrity=$(sqlite3 -bail -readonly "$db" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$db" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
sqlite3 -bail -readonly "$db" 'SELECT max(version) FROM schema_migrations; SELECT count(*) FROM content;'
```

<a id="topic-5"></a>

## 5. Prepare a single poller

Complete steps 2–4 without a Telegram, panel or merchant secret. Keep the poller stopped. For the integrated service, confirm the TOML values and obtain the credentials now. For a limited test skip service credentials and use only `test-telegram` with the separate profile below.

1. In Telegram verify the official **@BotFather**, use `/newbot` and follow the prompts for display name and unique username. Save the token directly to a private password manager. Its decimal prefix before the colon is the expected bot ID. Startup compares it with `getMe`. Revoke exposed tokens in BotFather and replace the protected file while intake is stopped.
2. Obtain each administrator's **numeric user ID** from a trusted Telegram update belonging to that person. For a fresh bot with no webhook or poller, have just the intended administrator send an agreed private message. Read `message.from.id` from that update in your private Bot API client using [getUpdates](https://core.telegram.org/bots/api#getupdates), verify the person independently and protect the response. Never put the token into browser history, request logs or shell arguments. Repeat for test participants. Usernames can change. Support actions require an administrator. A test participant gains no administrative rights.
3. For the service open **Admins → Token → Add** in the panel. Set a description and a lifetime in whole days (0 for unlimited). Keep the full token in a private vault. Reuse an existing dedicated token file if already provisioned. Obtain merchant credentials from the approved Platega account. Check that polling has no competing process or Telegram webhook. Only the optional Platega callback needs public ingress via its own HTTPS proxy.

As `sui-bot` in Bash with recording disabled, define this helper. Enter one value without quotes at each prompt. A nonempty private file already owned by this account is reused. Review unexpected files or permissions separately. For a limited test call `save_once test-telegram` instead of the service calls.

```bash
set +x
set -euo pipefail
umask 077
save_once() (
  set -eC
  path=/etc/s-ui-node-bot/$1
  test ! -L "$path"
  if test ! -e "$path"; then
    read -r -s -p "$1: " value
    printf '\n'
    test -n "$value"
    printf '%s\n' "$value" > "$path"
    unset value
  fi
  test -f "$path"
  test -s "$path"
  test -O "$path"
  mode=$(stat -c %a "$path")
  test "$mode" = 600
)
```

For the service run this once.

```bash
save_once panel
```

Immediately [perform the read-only panel API check](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.md#topic-1) as `sui-bot` using that same file. A successful response must contain the client array. Stop on any failure. Check the URL, trust chain, file permissions, expiry and token owner before retrying. Do not issue or write a second token for the check. Then run the remaining commands and review the service TOML again.

```bash
save_once telegram
save_once merchant
save_once provider
```

If any step fails leave the poller stopped. Check local files without printing secrets, rerun the specific check, then exit the service account shell before using root. If startup fails, run `systemctl stop sui-bot` and inspect the private journal before any retry.

### Limited test

Save this **separate** minimal example as `/etc/s-ui-node-bot/test.toml`, mode 0600. Replace the three synthetic IDs. Use a separate database and put only a dedicated test bot's token in `test-telegram`. Before running, verify outbound permissions, no active webhook and no other owner. For an integrated test add the `panel` table with a separate lab token. Add provider settings only for an authorized isolated service.

```toml
database = "/var/lib/sui-bot/test.sqlite"
content_file = "/opt/sui-bot/app/resources/prototype.ru.json"
timezone = "Europe/Moscow"

[telegram]
expected_bot_id = 123456789
administrators = [987654321]
test_users = [42]
token_file = "/etc/s-ui-node-bot/test-telegram"
```

Use the following foreground command only when ready for actual Telegram activity. Substitute the numeric test bot ID. Check `/start` and `/admin` privately, then stop with Ctrl+C and confirm shutdown before continuing. Exit the service-user shell with `exit`.

```bash
cd /opt/sui-bot/app
SUI_BOT_TEST_BOT_ID=123456789 .venv/bin/python -m sui_bot.prototype \
  --config /etc/s-ui-node-bot/test.toml
```

### Service after approval

As root save the following as `/etc/systemd/system/sui-bot.service`, owned by root, mode 0644. The Python installed by uv must remain visible to the service user. With this layout its home is `/var/lib/sui-bot`. Keep the environment at the path where it was built. The callback table may be omitted for polling-only reconciliation.

```ini
[Unit]
Description=S-UI Nodes Telegram bot
Wants=network-online.target
After=network-online.target
StartLimitBurst=3
StartLimitIntervalSec=300

[Service]
Type=simple
User=sui-bot
WorkingDirectory=/opt/sui-bot/app
ExecStart=/opt/sui-bot/app/.venv/bin/sui-bot serve --config /etc/s-ui-node-bot/service.toml
Restart=on-failure
RestartSec=20
TimeoutStopSec=90
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/sui-bot
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
```

Run from `/` as root only after reviewing pending orders and deliveries. The service can migrate before Telegram rejects the identity. Back up existing data before **any** start. If startup fails, stop restart attempts with `systemctl stop sui-bot`. Investigate file ownership, paths, the test variable, webhook and single ownership. Never drop pending updates as a startup shortcut.

```bash
cd /
systemd-analyze verify /etc/systemd/system/sui-bot.service
systemctl daemon-reload
systemctl start sui-bot
systemctl is-active sui-bot
systemctl show sui-bot -p MainPID -p NRestarts
journalctl -u sui-bot -n 50 --no-pager
```

<a id="topic-6"></a>

## 6. Verify before opening sales

Check an authorized private chat, admin access and rejection for an ordinary participant, then refresh [the first tariff and native group](offers.md). Confirm the subscription of a manually matched customer and perform a read after restart. An active process cannot prove merchant access. Separately verify [payments](payments.md) and [support](support.md). Only after acceptance run `systemctl enable sui-bot`. A graceful restart uses `systemctl restart sui-bot`. Check the same facts again and compare outstanding deliveries. For rollback, data transfer and retirement see [operations](operations.md). Stop on evidence of duplicate ownership or any uncertain external result.
