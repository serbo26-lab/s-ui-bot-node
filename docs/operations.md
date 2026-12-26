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

On a panel failure the private service log records one fixed event. `panel_connect_error` means connection setup failed, `panel_connect_timeout` means setup timed out and `panel_pool_timeout` means no pooled connection became available in time. `panel_read_timeout`, `panel_write_timeout`, `panel_deadline` and `panel_transport_error` indicate a read timeout, write timeout, total deadline or another transport failure. A deadline alone does not identify a phase. Check event counts alongside load and worker state. Treat a write with an unknown outcome as a reconciliation case. Keep request logs disabled.

On the built-in HTTP transport the last observed stage can refine the total deadline. The suffixes `_before_io`, `_connect`, `_write` and `_read` mean no I/O event yet, TCP or TLS setup, sending the request and receiving the response respectively. The first can include pool wait. It alone does not establish pool exhaustion.

Use the [installation layout](install.md) and Bash as root from `/` on the bot host. Keep one poller across all hosts. A running service can have pending payments or deliveries. Check `systemctl show sui-bot -p ActiveState -p NRestarts` and `journalctl -u sui-bot --since today --no-pager` privately. Compare administration reports, aging problems, scheduled reminders, worker warnings and actual provider events. Keep request logging off.

<a id="topic-1"></a>

## Make a coordinated backup

When reconciling several late renewals, match each order to its own receipt, application and added duration. Do not retry an earlier command to make up missing days. See [renewal evidence](settlement-and-renewal.md).

1. Suspend new sales and manual changes. Record the last confirmed provider event, outstanding disputes, unfulfilled orders, delivery attempts, schema, revision and worker state privately. Arrange to retain or recheck provider events during downtime. Stop manual prototypes as well. After the bot backup take [a panel recovery point](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/operations.md).
2. Check the actual TOML and unit. The source database can have a different name. The snapshot calls its copy `state.sqlite`. Include every referenced file, custom resource, separate test database and unit override in the backup plan. Protect the database and credentials with separate access controls in encrypted off-host storage.

**Prepare each version before the outage.** On a connected build host with the same OS, CPU and Python ABI, as `sui-bot` in the verified release directory, keep exactly one matching application wheel in `dist`. Check its digest against the trusted build record. Keep the Git checkout, lock and original seed together. Stage every dependency and retain the complete uv Python 3.14 installation, system packages and a matching OS image. The disposable staging environment is separate. If the kit already exists, verify it or build a fresh one in a new directory.

```bash
set -euo pipefail
umask 077
kit=$PWD/dist/offline
test ! -e "$kit"
mkdir -p "$kit/wheels"
/opt/sui-tools/bin/uv export --frozen --no-dev --no-emit-project --no-header \
  --format requirements-txt --output-file "$kit/runtime.txt" >/dev/null
staging=$(mktemp -d) || exit 1
.venv/bin/python -I -m venv "$staging"
"$staging/bin/python" -m pip download --only-binary=:all: --require-hashes \
  -r "$kit/runtime.txt" -d "$kit/wheels"
(cd dist && sha256sum ./*.whl ../uv.lock offline/runtime.txt offline/wheels/*.whl > recovery.sha256)
(cd dist && sha256sum --strict -c recovery.sha256)
```

Transfer the verified `dist` tree to the matching release path and keep the manifest independently. Back up the **effective unit**, including any drop-ins. As root check `systemctl cat sui-bot` privately, compare `WorkingDirectory`, `ExecStart`, its shebang, environment files, the real TOML, resource file and database. Confirm the loaded unit matches the running command and has no unapplied edits. Follow every referenced file. The example assumes a direct executable, absolute simple paths without spaces or symlinks, uv under the service home and secrets inside `/etc/s-ui-node-bot`. For a wrapper, alternate interpreter, external files, override paths or extra databases resolve the actual targets first. Extend `extra` with each additional file or directory relative to `/` and snapshot additional SQLite databases separately. Keep the service account and its files under trusted administrative control. Do not execute its Python as root.

```bash
cd /
set -euo pipefail
umask 077
as_bot() { runuser -u sui-bot -- "$@"; }
app=$(systemctl show sui-bot -p WorkingDirectory --value) || exit 1
command_line=$(systemctl show sui-bot -p ExecStart --value) || exit 1
unit=$(systemctl show sui-bot -p FragmentPath --value) || exit 1
overrides=$(systemctl show sui-bot -p DropInPaths --value) || exit 1
test "$unit" = /etc/systemd/system/sui-bot.service
[[ $app =~ ^/opt/sui-bot/[a-zA-Z0-9_-][a-zA-Z0-9._-]*$ ]]
exe=$app/.venv/bin/sui-bot
[[ $command_line == *"path=$exe ; argv[]=$exe serve --config "* ]]
cfg=${command_line#*"argv[]=$exe serve --config "}
cfg=${cfg%%" ;"*}
[[ $cfg =~ ^/etc/s-ui-node-bot/[a-zA-Z0-9_-][a-zA-Z0-9._-]*\.toml$ ]]
test -x "$exe"
test ! -L "$app"
test ! -L "$unit"
test ! -L "$cfg"
py=$app/.venv/bin/python
prefix=$(as_bot "$py" -I -c 'import sys; print(sys.base_prefix)') || exit 1
[[ $prefix == /var/lib/sui-bot/.local/share/uv/python/cpython-3.14.* ]]
test -x "$prefix/bin/python3.14"
entry=$(head -n 1 "$exe") || exit 1
[[ $entry == "#!$py" || $entry == "#!$py"3* ]]
paths=$(as_bot "$py" -I - "$cfg" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.loads(Path(sys.argv[1]).read_text())
for name in ("database", "content_file"):
    path = Path(data[name])
    if not path.is_absolute() or path.resolve(strict=True) != path or "\n" in str(path):
        raise SystemExit(1)
    print(path)
PY
) || exit 1
mapfile -t files <<<"$paths"
db=${files[0]}
seed=${files[1]}
test -s "$db"
test -s "$seed"
test -s "$app/uv.lock"
wheels=("$app"/dist/*.whl)
test "${#wheels[@]}" -eq 1
test -s "${wheels[0]}"
(cd "$app/dist" && as_bot sha256sum --strict -c recovery.sha256)
revision=$(as_bot git -C "$app" rev-parse HEAD) || exit 1
changes=$(as_bot git -C "$app" status --porcelain --untracked-files=no) || exit 1
test -z "$changes" || exit 1
printf '%s\n' "$app" "$exe" "$cfg" "$db" "$seed" "$prefix" "$revision" "$overrides"
df -h /var /opt
install -d -m 0700 /var/backups/sui-bot-private
snap=$(mktemp -d /var/backups/sui-bot-private/point.XXXXXXXX)
printf '%s\n' "$snap"
systemctl stop sui-bot
state=$(systemctl show sui-bot -p ActiveState --value) || exit 1
test "$state" = inactive
sqlite3 -bail -readonly "$db" ".backup '$snap/state.sqlite'" || exit 1
test -s "$snap/state.sqlite"
integrity=$(sqlite3 -bail -readonly "$snap/state.sqlite" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$snap/state.sqlite" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
printf '%s\n' "$app" "$exe" "$cfg" "$db" "$seed" "$prefix" "$revision" > "$snap/layout"
as_bot git -C "$app" bundle create - HEAD > "$snap/source.bundle"
extra=()
if test -n "$overrides"; then
  read -ra drops <<<"$overrides"
  for path in "${drops[@]}"; do
    test -f "$path"
    extra+=("${path#/}")
  done
fi
tar -cpf "$snap/runtime.tar" etc/s-ui-node-bot "${unit#/}" "${prefix#/}" \
  "${app#/}/resources" "${app#/}/pyproject.toml" "${app#/}/uv.lock" \
  "${app#/}/dist" "${extra[@]}"
cp -- "$seed" "$snap/active-seed.json"
(cd "$snap" && sha256sum state.sqlite runtime.tar source.bundle layout active-seed.json > SHA256SUMS)
(cd "$snap" && sha256sum --strict -c SHA256SUMS)
```

Keep the manifest independently. `.backup` includes committed WAL data. A copy of the main file during writes can omit it. Check the following aggregate values on the original and restored databases. Match the first result to the captured version (68 for the previous baseline, 69 with the referral migration). Reconcile amounts, individual order states and receipts privately as well. Matching counts alone cannot establish equivalence.

```bash
sqlite3 -bail -readonly "$snap/state.sqlite" <<'SQL'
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

When matching a customer report to S-UI, open the staff profile to check the
full subscription name. Several subscriptions can share a shortened label.
Refreshing the customer card updates the display without rotating its links.

**Payment supervision.** In the administrator payment directory use
`Нужна проверка` to inspect unmatched amounts and identity checks, unfulfilled
payments and failed access corrections. Open the original order from the
private alert and inspect its evidence before taking action. Never extend a
subscription manually just because the panel reply was lost.

The bot alerts current administrators on verification conflicts, rejected
paid changes, expired paid upgrade quotes and refund corrections under review.
Other unfulfilled receipts have a five-minute grace period. A continuing
problem gets a reminder after six hours. A previously notified administrator
receives a recovery message once both payment and access are confirmed.
Unpaid pending invoices and imported history do not trigger these alerts.
Check the directory directly if Telegram delivery fails.

During rehearsal, delay the first successful panel read after a save.
Restart the workers and verify one panel mutation, one fulfilled order and
one customer receipt. Also exercise a rejected mutation and a mismatched
amount. Neither may silently become a successful delivery.

1. Block outbound access on a separate machine with matching OS libraries. Compare `SHA256SUMS` with the independent record. As root inspect the archive and copy only trusted inputs to a new empty private workspace owned by `sui-bot`. Set `work` to that absolute path. As that user run the following. Inspect archive entries and reject unexpected paths or links before extraction. No poller runs during rehearsal.

```bash
set -euo pipefail
umask 077
cd "$work"
sha256sum --strict -c SHA256SUMS
tar -tf runtime.tar
mkdir tree
tar --no-same-owner -xpf runtime.tar -C tree
mapfile -t layout < layout
app=${layout[0]}
cfg=${layout[2]}
db=${layout[3]}
seed=${layout[4]}
prefix=${layout[5]}
revision=${layout[6]}
test ! -e restored
git clone --no-checkout ./source.bundle restored
git -C restored switch --detach "$revision"
cmp restored/uv.lock "tree$app/uv.lock"
cmp restored/pyproject.toml "tree$app/pyproject.toml"
dist=$work/tree$app/dist
(cd "$dist" && sha256sum --strict -c recovery.sha256)
"$work/tree$prefix/bin/python3.14" -I -m venv "$work/restored/.venv"
python=$work/restored/.venv/bin/python
"$python" -m pip install --no-index --find-links="$dist/offline/wheels" \
  --require-hashes -r "$dist/offline/runtime.txt"
"$python" -m pip install --no-index --no-deps "$dist"/*.whl
"$python" -m pip check
cp -- state.sqlite rehearsal.sqlite
chmod 0600 rehearsal.sqlite
cp -- "tree$cfg" rehearsal.toml
chmod 0600 rehearsal.toml
```

2. In `rehearsal.toml` set `database` and `content_file` to the absolute paths of `rehearsal.sqlite` and `active-seed.json` in this workspace. Check the original values in `layout`. The seed includes local file changes. The database preserves edited SQL texts and entities. Keep external secrets sealed. Run the following in the same shell on the copy only. A staged legacy database has a separate [activation procedure](migration.md).

```bash
set -euo pipefail
export SUI_BOT_CONFIG_DIRECTORY="$work"
cd "$work/restored"
cfg="$work/rehearsal.toml"
.venv/bin/sui-bot sync-content --config "$cfg"
.venv/bin/sui-bot sync-content --config "$cfg"
test -s "$work/rehearsal.sqlite"
integrity=$(sqlite3 -bail -readonly "$work/rehearsal.sqlite" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$work/rehearsal.sqlite" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
```

3. Compare [text decisions](stock-upgrade.md), custom entities, drafts, empty and deleted values, migration checksums, financial totals, trial history and pending claims. Repeat integrity and foreign key checks. Expect zero additions and updates on the second pass. Do not edit the migration ledger. If you have only a damaged snapshot, stop and locate another copy.
4. For an update, install the new verified wheel, lock and seed in a fresh version directory. Use a virtual environment built at its final path. Keep the existing database and configured custom file under backup. With all writers stopped repeat the reviewed migration against the intended database. Adjust the unit's working directory and executable, and the TOML seed path consistently. For a transfer restore into an empty database directory with no stale `-wal` or `-shm` siblings. Set owner `sui-bot`, database and secrets 0600, private directories 0700. Keep the old machine isolated throughout. After A → B, repeat the backup against the reloaded B unit. Require B in `layout`, the wheel digest, Git revision, interpreter, lock, seed path and TOML. Restore B from that snapshot on the isolated machine with all package indexes disabled. For actual recovery recreate B at the recorded absolute paths and rebuild the virtual environment there using the same offline steps. Restore the unit, drop-ins and private files with their recorded owners. Check the TOML again before startup. Do not copy a virtual environment between paths.
5. Compare panel URL, token access, conditional mode, approved sources and Telegram identity. Retain the same bot identity to reuse Telegram file IDs. Verify callback routing, reconcile outstanding events, then as root run `systemctl daemon-reload` and `systemctl start sui-bot`. Confirm one owner, administrative permissions, subscription reads and financial history before reopening. Check queue progress and notification duplicates.

<a id="topic-3"></a>

## Rollback and removal

> **A database rollback can lose payments and replay messages.** Stop the candidate and preserve its entire state first. Reconcile all events since the snapshot with the provider and panel. Unknown dispatches require investigation. Do not resubmit a renewal, refund or broadcast on the basis of missing local history.

Restore the previous application, interpreter, lock, seed, TOML, unit and verified database together. Repeat the checks above. Use [payment recovery](payment-recovery.md) for missing evidence and [the optional import guide](migration.md) only for a separately reviewed historical transfer.

For retirement, take and test a final backup, resolve financial obligations, redirect or retire callbacks and run `systemctl disable --now sui-bot`. Verify no poller remains. Quarantine the unit outside systemd search paths, reload systemd and retain application data under the agreed retention policy. Revoke dedicated credentials only when no successor needs them. Removing this bot does not cancel panel clients or provider transactions. Retain the service account until ownership of all retained files is resolved.

The native client can retain all four connections between requests. The maximum concurrency remains four per transport. A custom HTTPX transport owns its own pool and must set limits explicitly for comparable measurements. Measure entire actions and individual reads separately.
