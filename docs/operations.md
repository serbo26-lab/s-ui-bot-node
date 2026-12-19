# Maintain, restore or retire a bot

[English](operations.md) | [Русский](operations.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Make a coordinated backup](#topic-1)
1. [Rehearse upgrades and recovery](#topic-2)
1. [Rollback and removal](#topic-3)
<!-- /contents -->

Use the [installation layout](install.md) and Bash as root from `/` on the bot host. Keep one poller across all hosts. A running service can have pending payments or deliveries. Check `systemctl show sui-bot -p ActiveState -p NRestarts` and `journalctl -u sui-bot --since today --no-pager` privately. Compare administration reports, aging problems, scheduled reminders, worker warnings and actual provider events. Keep request logging off.

<a id="topic-1"></a>

## Make a coordinated backup

1. Suspend new sales and manual changes. Record the last confirmed provider event, outstanding disputes, unfulfilled orders, delivery attempts, schema, revision and worker state privately. Arrange to retain or recheck provider events during downtime. Stop manual prototypes as well. After the bot backup take [a panel recovery point](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/operations.md).
2. The commands below assume a service using `state.sqlite`. Check the actual TOML first. Stop if the configured paths differ. Include every referenced file, custom resource, separate test database and unit override in the backup plan. Protect the database and credentials with separate access controls in encrypted off-host storage.

```bash
cd /
set -euo pipefail
umask 077
systemctl stop sui-bot
test "$(systemctl show sui-bot -p ActiveState --value)" = inactive
db=/var/lib/sui-bot/state.sqlite
test -s "$db"
df -h /var /opt
install -d -m 0700 /var/backups/sui-bot-private
snap=$(mktemp -d /var/backups/sui-bot-private/point.XXXXXXXX)
printf '%s\n' "$snap"
sqlite3 -readonly "$db" ".backup '$snap/state.sqlite'"
test "$(sqlite3 -readonly "$snap/state.sqlite" 'PRAGMA integrity_check;')" = ok
test -z "$(sqlite3 -readonly "$snap/state.sqlite" 'PRAGMA foreign_key_check;')"
runuser -u sui-bot -- git -C /opt/sui-bot/app rev-parse HEAD > "$snap/revision"
tar -cpf "$snap/runtime.tar" etc/s-ui-node-bot etc/systemd/system/sui-bot.service \
  opt/sui-bot/app/resources opt/sui-bot/app/pyproject.toml opt/sui-bot/app/uv.lock opt/sui-bot/app/dist
(cd "$snap" && sha256sum state.sqlite runtime.tar revision > SHA256SUMS && sha256sum --strict -c SHA256SUMS)
```

Keep the manifest independently. `.backup` includes committed WAL data. A copy of the main file during writes can omit it. Check the following aggregate values on the original and restored databases. At schema 68 the first result must be 68. Reconcile amounts, individual order states and receipts privately as well. Matching counts alone cannot establish equivalence.

```bash
sqlite3 -readonly "$snap/state.sqlite" <<'SQL'
SELECT max(version) FROM schema_migrations;
SELECT count(*) FROM content;
SELECT count(*) FROM commercial_orders;
SELECT count(*) FROM payment_receipts;
SELECT count(*) FROM payment_adjustments;
SELECT count(*) FROM native_edit_receipts;
SELECT count(*) FROM telegram_delivery_jobs;
SQL
```

<a id="topic-2"></a>

## Rehearse upgrades and recovery

1. On a separate machine with outbound access blocked, verify the manifest from its trusted copy, inspect `tar -tf runtime.tar` and extract to an empty private folder. Build the matching environment from Git, lock and wheel using the installation procedure. Restore the actual seed and copy the configuration with restrictive modes. Point a private rehearsal TOML at a separate writable copy of the SQLite backup and the preserved seed. Use absolute paths. Never start a poller to test data recovery.
2. As the service user run these commands from the candidate app directory. `SUI_BOT_CONFIG_DIRECTORY` must contain the rehearsal TOML. Both calls change the copy. A staged legacy database has a separate [activation procedure](migration.md).

```bash
umask 077
export SUI_BOT_CONFIG_DIRECTORY=/etc/s-ui-node-bot
cfg="$SUI_BOT_CONFIG_DIRECTORY/rehearsal.toml"
.venv/bin/sui-bot sync-content --config "$cfg"
.venv/bin/sui-bot sync-content --config "$cfg"
```

3. Compare [text decisions](stock-upgrade.md), custom entities, drafts, empty and deleted values, migration checksums, financial totals, trial history and pending claims. Repeat integrity and foreign key checks. Expect zero additions and updates on the second pass. Do not edit the migration ledger. If you have only a damaged snapshot, stop and locate another copy.
4. For an update, install the new verified wheel, lock and seed in a fresh version directory. Use a virtual environment built at its final path. Keep the existing database and configured custom file under backup. With all writers stopped repeat the reviewed migration against the intended database. Adjust the unit's working directory and executable, and the TOML seed path consistently. For a transfer restore into an empty database directory with no stale `-wal` or `-shm` siblings. Set owner `sui-bot`, database and secrets 0600, private directories 0700. Keep the old machine isolated throughout.
5. Compare panel URL, token access, conditional mode, approved sources and Telegram identity. Retain the same bot identity to reuse Telegram file IDs. Verify callback routing, reconcile outstanding events, then as root run `systemctl daemon-reload` and `systemctl start sui-bot`. Confirm one owner, administrative permissions, subscription reads and financial history before reopening. Check queue progress and notification duplicates.

<a id="topic-3"></a>

## Rollback and removal

> **A database rollback can lose payments and replay messages.** Stop the candidate and preserve its entire state first. Reconcile all events since the snapshot with the provider and panel. Unknown dispatches require investigation. Do not resubmit a renewal, refund or broadcast on the basis of missing local history.

Restore the previous application, interpreter, lock, seed, TOML, unit and verified database together. Repeat the checks above. Use [payment recovery](payment-recovery.md) for missing evidence and [HOTFIX166](migration.md) only for a separately reviewed historical transfer.

For retirement, take and test a final backup, resolve financial obligations, redirect or retire callbacks and run `systemctl disable --now sui-bot`. Verify no poller remains. Quarantine the unit outside systemd search paths, reload systemd and retain application data under the agreed retention policy. Revoke dedicated credentials only when no successor needs them. Removing this bot does not cancel panel clients or provider transactions. Retain the service account until ownership of all retained files is resolved.
