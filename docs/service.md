# Single-host service candidate

[English](service.md) | [Русский](service.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Build and configuration](#topic-1)
1. [Mutually exclusive operation](#topic-2)
1. [Restart with an existing database](#topic-3)
1. [Example systemd unit](#topic-4)
1. [Observe, back up and restore](#topic-5)
<!-- /contents -->

**Before migrating to 69**, keep a [recoverable kit](operations.md) for the running version. Check [older referral awards](service-desk.md) and [legacy prices](offers.md). New text keys `catalog.period.minimum` and `access.free_status` are seeded in SQL. Check that the local review template still renders `{fee}` and preserves staff changes. Never start the older application on the upgraded file.

For a new host follow [the installation sequence](install.md) first. This entry point is available for review. Deployment, real merchant approval,
external link preservation, safe native correction and data cutover remain
separate gates. The acceptance process never starts a live public bot.

<a id="topic-1"></a>

## Build and configuration

Use a private Linux host with Python 3.14 and the checked-out, reviewed Git
revision. Build with the checked-in dependency lock and pinned Hatch backend.
The wheel contains the package, ordered migrations and Russian SQL seed.
Retain the revision, lockfile, built wheel and its SHA-256 together.

After Python quality succeeds, CI builds the reviewed head in a clean job
and checks that its Git tree matches the tested tree. The artifact named
`s-ui-node-bot-<full commit SHA>` contains the wheel, `uv.lock` and
`SHA256SUMS`. Confirm the repository, workflow run and full revision before
extracting into an empty private directory. Run `sha256sum --strict -c SHA256SUMS`
there and compare the included lock with the reviewed checkout. The build job
checks dependencies, the installed CLI and the packaged Russian seed. Retain
the separate analysis and acceptance results for the same revision.

Before initialization, stop writers and snapshot the bot database.
Run the [SQL upgrade and review](stock-upgrade.md) for migrations 64 through 67.
Migration 68 tracks [refund rechecks](settlement-and-renewal.md) without rebooking money. Migration
61 backfills confirmed full refunds without a native send claim. Migration 62
adds bot-local expiry outcomes, invoice dismissals, trial cleanup fences and
historical projections. Migration 63 records native command outcomes
separately from readback. Inspect payment history and outstanding claims
before enabling consumers. Suspended edits and corrections from earlier
versions require review. Keep unknown effects under reconciliation, even
when a manual edit has produced matching terms. To roll
back restore the matching pre-upgrade data and code together, reconciling
any intervening provider events before reactivation.

```sh
uv sync --frozen --no-dev --no-install-project --python 3.14
uv build --wheel --out-dir dist
uv pip install --no-deps dist/*.whl
uv pip check
sha256sum dist/*.whl
.venv/bin/sui-bot --help
```

Use a dedicated non-root service account. Keep private directories mode 0700,
configuration and all secret files 0600. Provide an absolute TOML path under
the trusted configuration directory. The default is /etc/s-ui-node-bot.
Set SUI_BOT_CONFIG_DIRECTORY before import for an isolated test. The seed can
be copied from resources/prototype.ru.json at the same revision or extracted
from sui_bot/resources/ru.json in the wheel. Setup adds missing keys and upgrades proven stock values. Edited, intentionally empty and deleted content is retained.
Review older stored welcomes and explanatory text in the editor.

Illustrative paths and synthetic identifiers follow. Supply the actual values
only in private storage. An API path includes the configured panel web path.
Each credential file contains just its corresponding value.

```toml
database = "/var/lib/sui-bot/state.sqlite"
content_file = "/opt/sui-bot/app/resources/prototype.ru.json"
timezone = "Europe/Moscow"

[telegram]
expected_bot_id = 123456789
administrators = [1]
token_file = "/etc/s-ui-node-bot/telegram"

[panel]
key = "primary"
api_url = "https://panel.example.test:2095/app/apiv2"
token_file = "/etc/s-ui-node-bot/panel"
# Enable only with the conditional native client API installed.
conditional_client_writes = false

[payments.provider]
merchant_id_file = "/etc/s-ui-node-bot/merchant"
secret_file = "/etc/s-ui-node-bot/provider"

[payments.http]
bind_host = "127.0.0.1"
port = 18766
path = "/payments/platega"
```

The HTTP section is optional. Only expose the authenticated callback path
through a separately secured HTTPS reverse proxy. Reconciliation also checks
the provider independently. No startup charge or live provider credential
probe is made. Verify merchant access in a designated acceptance environment
before opening sales. Keep new admissions off until the commercial paths pass.
See [payment runtime](payment-runtime.md) and [native reads](native-panel-reads.md).

<a id="topic-2"></a>

## Mutually exclusive operation

- For the dedicated, isolated test bot configure telegram.test_users, pin
  SUI_BOT_TEST_BOT_ID, and run `python -m sui_bot.prototype --config FILE`.
  Only those users and configured administrators may interact. This path can
  perform real mutations when connected to services. Use isolated services.
- For an approved release use `sui-bot serve --config FILE`. It refuses the
  test variable and any test participant list. This permits ordinary customers
  in their own private chat and keeps administration restricted to configured
  numeric IDs. An identity mismatch, existing webhook, missing integration or
  invalid provider files prevents polling. A temporary native API failure
  leaves independent support, FAQ and payment intake available. Native
  issuance still requires current panel evidence.
- Both commands reserve bot identity and resolved database path for the
  lifetime of the process using local Linux abstract sockets. This covers one
  network namespace. A separate host or network namespace needs an operational
  single-owner handoff. Never run two copies with the same Telegram identity.
- The service migrates and seeds before starting consumers. An offline import
  requires its matching activation record. The application opens one polling dispatcher
  with the same order, support, delivery, trial, reconciliation, reminder,
  menu, external source and alert lifecycles as the isolated candidate.
  Polling admits at most sixteen updates concurrently. The shared per-actor
  lock preserves a customer's input and callback sequence across these tasks.
  Polling shutdown releases the application workers and outbound clients.

<a id="topic-3"></a>

## Restart with an existing database

1. Confirm the designated test identity, webhook state and sole polling
   owner. Investigate pending updates without discarding them. Rehearse on
   a consistent backup made with the SQLite backup API. Keep the prior
   code, data, resources and settings together for rollback.
2. Run `sui-bot initialize --config FILE` on a separate working copy in
   isolation. This migrates the bot database, checks activation, synchronizes
   content and initializes monitoring. Repeat and check integrity, foreign keys,
   existing orders, trials, role settings and delivery receipts. Both polling
   entry points prepare local data before Telegram confirms identity and
   webhook state. A later startup error can leave the database upgraded.
3. Review delivery attempts, support deadlines, confirmed broadcasts,
   direct messages, reminders and refund notices. A restored prototype checks
   current recipients before sending. Removed recipients can have unstarted
   work retired. Empty `test_users` leaves administrators as the only actors.
   This list does not restrict every background panel operation.
   Both modes require a known, reachable customer for expiry reminders.
   Check imported activity and messaging failure times before startup.
   See [reminder delivery](expiry-reminders.md#assembled-delivery-candidate).
4. A prototype with no panel or payment sections still runs Telegram
   workers and scheduled source checks. Public HTTPS feeds can be polled even
   with empty private allowlists. Verify stored sources and restrict outbound
   access before connecting a copy. A provider-free runtime with a panel can
   apply earlier orders, correct access and maintain technical bindings.
   Conditional mode additionally enables trial pruning and managed link
   reconciliation. The first cycle can run immediately.
5. Keep the journal private. The prototype, service and maintenance
   entry points install the same restricted root logger before parsing
   arguments and loading configuration. Dependency events omit message
   bodies, exception details, request URLs and Telegram identities. Invalid
   options produce a usage error without echoing unexpected values.
   Operational failures exit with a short message and no traceback. Direct
   Python library callers remain responsible for handling exceptions.
   On unexpected activity stop the single owner and reconcile external
   effects before restoring an earlier database. A local rollback cannot
   recall sent messages or reverse external transactions.

The configured IANA timezone is used by SQL-backed date renderers, reminders
and monitoring periods. Invalid names fail configuration loading.
See [the correction contract](pr105-corrections.md) for conditional native
writes and the corresponding panel changes.

<a id="topic-4"></a>

## Example systemd unit

Install only after acceptance, with the paths and user adjusted for the host.

```ini
[Unit]
Description=S-UI Node Bot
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

<a id="topic-5"></a>

## Observe, back up and restore

See [backup and recovery](operations.md). Review the service state, restart count and sanitized warning levels in the
journal. Keep debug and request logs disabled. Confirm a private /start and
/admin under the appropriate roles, native refresh, pending reconciliation
age, menu and delivery receipts and payment callback reachability. An active
process alone cannot prove provider connectivity. Never paste endpoint values,
tokens or database contents into an issue.

Before any upgrade freeze new operations and capture outstanding order IDs,
provider events and uncertain deliveries privately. Gracefully stop the one
poller. With a private umask take a SQLite online backup using the SQLite
backup API or the CLI .backup command, preserving the database with its WAL
transactions. Protect the seed, configuration, secret references and prior
build separately. Restore the backup to a different directory first, check
PRAGMA integrity_check and foreign_key_check, compare business counts and run
the candidate offline. Do not copy the main database alone during WAL writes.

For rollback stop the candidate, preserve its full state and reconcile events
accepted after the snapshot. Restore the last compatible binary, lock, seed,
configuration and tested database together with no stale sidecars. Do not
roll back payment evidence or resubmit ambiguous effects. Confirm provider and
native outcomes for outstanding work before resuming one owner. See
[migration](migration.md) for the stricter historical cutover gate.

### Optional feed approvals

Both lists default to empty. Before enabling conditional writes, review
stored and imported subscriptions against `native_feeds`. Once restarted,
the worker removes unapproved bot-owned subscription rows during reconciliation.
Edit the private configuration only after the
resolver-specific checks in [external sources](external-sources.md). Example
with no approved endpoints follows.

```toml
[source_trust]
native_feeds = []
local_downloads = []
```

Public HTTPS expansion by the bot retains independent DNS, TLS, response
and redirect checks. Protect URLs in backup files as carefully as credentials.
