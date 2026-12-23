# Optional legacy data import

[English](migration.md) | [Русский](migration.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Use this guide only to import historical records from HOTFIX166. Skip it for fresh installations, routine bot database upgrades and connections to existing S-UI installations without a bot archive.

> **Start with a [restorable backup](operations.md).** Use new private copies for every rehearsal. Keep intake, callbacks, payment workers and scheduled jobs off. This procedure grants no production authorization. A real HOTFIX166 archive still requires independent acceptance.

The [commercial marker import](commercial-marker-import.md) supplies the old
catalog's names and exact aliases for native subscription reads without panel
enrollment. It is only a recognition bootstrap, not the complete business-data
import or evidence of cutover readiness.

Preserve the complete known-user directory, real payment history, pending and
paid-but-unapplied orders, subscription ownership and paid rights, referral
balances and qualification history, support tickets and attachment references,
FAQ IDs/routes/content, proxy metadata, external-source assignments and reminder
deduplication history. Keep a verifiable source archive even when records are
excluded from working reports, such as the owner's historical Stars tests.

Preserve the existing panel database schema, client identity, exact names,
credentials, access and subscription URLs. Import performs no panel DDL, client
rewrite, credential regeneration or per-client registration. Existing structured
TGID in desc supplies current owner. Optional commercial markers retain their
existing meaning. Usernames do not establish ownership.

The membership rule accepts any native client with a valid
TGID and recognized commercial desc markers, including manually created clients.
Do not require proof of creation, an old payment, CLI enrollment or a provenance
registry. Empty/unrecognized descriptions are excluded. This does not create
financial receipts or referral qualification. See
[the compatibility reassessment](panel-api-reassessment.md).

Do not import old trial accesses or their issuance/eligibility history into the
new trial system. The administrator may remove expired old records separately. Migration deletes none of them. Preserve the source archive, and keep actual
commercial payment/refund/support history independently from the fresh trial
eligibility rules.

The replacement uses the existing production Telegram account at cutover. Its
token is outside this development environment. The prototype uses an independent
test bot, so production attachment `file_id` values cannot be assumed usable in
prototype tests.

The rehearsal report must reconcile counts, financial totals, unresolved
operations, expiry/quota state, ownership and links. Exercise an interrupted
import, an idempotent rerun and rollback. Specify how operations arriving during
cutover are accounted for. Do not remove the source data until verification and
an explicitly approved retention decision.

The actual-copy rehearsal must also compare panel sqlite_master objects and
client values before/after first startup and reads. Include columns, indexes,
views and triggers, not just table names. It must need no enrollment CLI and
must report which existing clients match, do not match or have invalid markers. Ordinary
native traffic updates are accounted for separately. This rehearsal has not
been performed by the architecture-only review.

## Prepare a HOTFIX166 rehearsal

1. In a new directory owned by the operator (mode 0700), use `umask 077`. Restore the detached bot snapshot as `legacy.sqlite`. If a journal or WAL is present, make another consistent backup with SQLite. Never discard sidecars to make a source pass. The adapter checks file type, checksum before and after reading, SQLite quick check and the required tables in `src/sui_bot/migration/hotfix166.py`.
2. Save `sui-bot export-schema > business-schema.json`. Prepare `reviewed-settings.json` as a **complete** `business-v1` package conforming to that schema. A TOML file or a table of plan names alone will fail. Review panel key, server code, plans and dated group facts, periods, aliases, policy, switches, information, text, media bot ID, reminder rules and unmapped fields. Source rows supply users, payments, referral bindings, restrictions, support, FAQ, proxies, feeds and reminder history. Account for all conflicts before continuing.
3. Independently compare `sha256sum legacy.sqlite reviewed-settings.json` with the signed-off archive record. Set `SOURCE_DIGEST` and `MAPPING_DIGEST` to the two verified 64-character lowercase hex strings. After export verify `sha256sum export.json` against the reported digest and use that value as `DIGEST`. Do the same for `approval.json` and `APPROVAL_DIGEST` only after review. Keep all files private.
4. Proceed in this order — export, inspect the exchange, stage twice, compare the isolated panel, review differences and decide on activation. Each altered source or mapping needs a new package and directory. Retain the old candidate for comparison.

## Local inbounds in HOTFIX166

Before export, add the relevant fields below to the reviewed business-v1
mapping. Use the effective IDs from the old configuration's
`sui.default_inbounds` and the matching entries from the isolated panel's
inbounds response. Copy only ID, type, tag and enabled status. Keep panel
credentials, client lists and protocol configurations out of the package.

```json
{
  "default_inbounds": [8],
  "local_inventory": [
    {"id": 7, "type": "vless", "tag": "example-a", "enable": true},
    {"id": 8, "type": "hysteria2", "tag": "example-b", "enable": true}
  ]
}
```

For each mapped tariff, the exporter matches one `tariff_overrides.key` by
offer key, server-qualified marker or alias. A disabled `main_inbounds_enabled`
produces an explicit empty list even if old IDs remain. An enabled tariff
uses `sui_inbounds` or the reviewed default. For the trial policy the source
fields are `app_settings.trial_double_vpn_enabled` and `trial_sui_inbounds`.
Old trial grants remain excluded. If there is no matching row, review the
mapping explicitly, especially for configuration-only tariffs. Supply sorted,
unique IDs as `plans[].group.local_ids` and top-level `trial_inbounds` where
needed. Omission preserves an unset policy. An explicit empty list means
node-only access. Conflicting selections, missing required defaults or
unavailable inventory entries stop export.

For a local-only group retain its actual `node_ids: []` and `compatible: false`
from the panel projection. The local selection supplies readiness. A mixed
group still requires every selected listener to match. Compare the counts
for `local_selections` (including explicit empty policies) and
`selected_listeners` (individual assignments) after staging.

Run `inspect-native` against the isolated panel with local credential support
(s-ui-node #76). It checks listener IDs, types, tags and availability, and
checks the enabled trial against its own selection and current basis group.
Changed or unusable assignments block approval. Correct the mapping or panel
inventory and rebuild the candidate and review evidence. The import only
configures future issuance in the bot database. It never rewrites panel clients.

## Offline rehearsal and source extraction

Use the bot CLI in an isolated private directory. The only supported input is
a reviewed normalized business-v1 JSON package. Migration 62 also supplies
an offline adapter for HOTFIX166's bot database. The source must be a detached,
checkpointed SQLite copy with its independently recorded digest. Extraction
uses SQLite read-only and immutable mode. It starts no worker and loads no
Telegram, panel or merchant credentials.

The reviewed settings package supplies the target tariff/group mapping,
configuration-owned defaults and editable text conversion. The adapter extracts
the known-user directory, dated financial evidence and events, support and
albums, FAQ, restrictions, referrals, proxy/source metadata and reminder
history from the actual source columns. A reviewed override must match a
unique source payment, its owner, timestamp, operation, tariff, provider,
transaction, currency, amount and discount. Both extraction paths accept RUB
for Platega and manual orders, and XTR for Stars. Marking historical Stars as
tests still requires the source count and excludes them from working reports.
An unsupported currency blocks export for independent reconciliation. Keep
the original archive intact. No conversion to RUB is inferred.

Always regenerate the payment review after a change to the source copy.
The exporter rebuilds the order from current rows and every verification event
before comparing a review. The only approved additions are historical terms
and an explicit test classification for a Stars payment. A stale cancellation,
changed timeline, different receipt, invented execution date or changed status
blocks export. An incompatible second verification also blocks export.

The adapter preserves each original `payment_events.payment_method` label
in `orders[].events[].payment_method`, including empty text and different
labels on successive attempts. A missing or SQL NULL label stays absent.
The separate order-level `method` requires independent evidence. For example,
the label `platega` identifies the provider in a verification event. It does
not identify a card, bank or other payment instrument. A label alone cannot
verify a payment. The original event details remain intact.

Earlier business-v1 exports without event labels still replay against their
original stages. To recover omitted labels, extract the detached source again
and review the fresh events before adding historical terms or marking a Stars
test. A review that omits or changes an available label fails comparison.
Use a new export and candidate for this review. Keep previous files intact.

The adapter cannot derive a verified refund amount or manual authorization
from an arbitrary legacy note. Adjustment events and unsupported refund or
dispute statuses remain unresolved for independent reconciliation. Keep the
original evidence. Do not remove events or override unresolved liabilities
to enable activation. Manual authorization and refund details in the normalized
exchange require dated independent proof and separate source comparison.

```sh
sui-bot export-hotfix166 --source legacy.sqlite --sha256 "$SOURCE_DIGEST" \
  --mapping reviewed-settings.json --mapping-sha256 "$MAPPING_DIGEST" \
  --destination export.json
```

The source and mapping are in the private working directory. The destination
must be a new JSON file in that directory. The command emits its digest.
It preserves the source and rejects live WAL/SHM/journal files.

1. Export the schema with `sui-bot export-schema`. Build the transform against
   a verified read-only source snapshot. Compare the program digest documented
   in the [API reassessment](panel-api-reassessment.md). Record the actual schema and immutable archive
   digests independently. Retain the originals, including excluded records,
   old reminders, external ownership evidence and unmapped fields. The package
   carries their provenance, not the originals. The transform and final counts
   must be reviewed against the source before cutover. Existing panel clients
   are matched by desc and never need registration in a second registry.
2. Run `sui-bot inspect-export --source export.json --sha256 "$DIGEST"` with
   the independently calculated exchange-file digest. It builds and removes a
   disposable candidate. No personal data appears in the count report. The
   64 MiB limit is on normalized JSON. Preserve attachment IDs and album
   membership, never inline media. The file, directory and database are private.
3. Run `sui-bot stage --source export.json --sha256 "$DIGEST" --destination candidate.sqlite`.
   Run from a private working directory containing the export. Only the fixed candidate.sqlite name in that directory is accepted. A short-lived database
   receives all bot migrations, followed by one immediate business transaction.
   The final link is exclusive and is created only after the closed database
   passes integrity, foreign key, checkpoint and replay checks. On restart a
   clean rebuild must match the logical dump of the existing stage. Never point
   this command to a running database. A changed package needs a fresh target.
4. Run the read-only panel comparison below on the isolated panel copy to compare owners, aliases, group fingerprints,
   readiness and unmatched counts. Resolve all discrepancies against the
   source. Do not repair marker text or enroll clients during import. Separately
   verify aliases, names, current credentials, active HAPP/Clash responses,
   support/media portability on the authorized bot, ownership of every external
   item and all pending merchant liabilities. The offline exchange checks alone do not perform these reads.
5. The rehearsal is ineligible for intake until an explicit offline activation
   has been recorded. Retain the checkpoint. Resolve every unmapped field,
   unresolved payment and pending application against its source before
   activation. No archived order can issue an invoice or native command.
   Actual-copy reconciliation and owner cutover approval are still required.

### What gets restored

Preserve chronological customer dates, optional unknown first seen, availability,
restriction decisions, switches, ordered plans and independent periods, bindings,
canonical keys and old aliases. A reviewed observed group snapshot must accompany
its timestamp. Published entries require a usable group and period. Preserve
FAQ root labels, parent-first tree and stable routes, Information, rich copy,
explicit blanks and tombstones, ticket and message IDs, notes, attachments,
proxies, source definitions, audiences, assignment and check metadata.

Historical merchant evidence stays in immutable historical_orders with the
original IDs, dated amounts, event labels, any independently documented
order method, proof digest and independent terms.
Unknowns cannot create invoices or authorize a native operation. Historical
test Stars are counted and excluded. An explicitly dated qualification imports
only with a binding and proven positive service. Full refunds reverse the
corresponding contribution. Old tests do not become trial grants. Independent
legacy reminder outcomes suppress both queued and direct admission under the
same native expiry and stage identity. Unmatched periods, legacy runs, old
links and ambiguous evidence require separate source reconciliation. Historical
orders use the same paged payment directory, profile totals and dated monitoring
as new orders. They keep separate evidence and cannot create new payments or
delivery commands. Historical Stars keep their currency and are excluded from
RUB totals. Complete reminder records retain their private payloads, and the
reminder administration includes a legacy-history view.

### Explicit activation

Inspect links.unapproved_source_ids before activation. These enabled native
feeds are absent from the exact native_feeds allowlist. Check each ID privately.
The comparison models conditional reconciliation, including removal of marked
rows on disabled and expired cards. Manual rows are preserved. Re-run inspection
after changing source approvals. Keep the same policy for the service.

Save the successful native inspection output as `native-review.json` (up to 16 KiB). Review `wrong_group`, `changed_groups` and `unready`. They must all be zero. Treat unexpected feed IDs as a manual stop. The activation code does not enforce that list. Its
`rehearsal_digest` identifies the logical candidate contents. After the
source, monetary reconciliation and media identity have been checked, prepare a private approval JSON (up to 8 KiB). Replace each placeholder with the verified digest. Set the media flag to true only after checking attachment identity.

```json
{
  "version": "activate-business-v1",
  "export_digest": "<SHA-256 of export.json>",
  "rehearsal_digest": "<logical candidate digest from inspection>",
  "native_comparison_digest": "<SHA-256 of native-review.json>",
  "media_checked": true
}
```

Run `sui-bot approve-stage --source approval.json --sha256 "$APPROVAL_DIGEST"
--destination candidate.sqlite` in the same private directory. The command
checks the exact inspection and candidate, refuses unresolved financial work
and requires media confirmation when attachments exist. With the writer
lock held, it recomputes the full logical digest before adding the activation
record. A change to a business row after inspection invalidates approval even
when the checkpoint still matches. Keep the candidate closed, investigate any
difference and repeat the independent comparison before issuing a new approval.
The command leaves services and intake offline. Deployment and the single-owner
handoff remain separate.

### Freeze, rollback and restart

At an authorized cutover, stop mutations and intake on the old bot, preserve
the callback backlog, and take consistent independently restorable snapshots.
Reconcile all transactions in flight and unresolved grants against the
merchant before enabling a single intake owner. Verify post-import counts,
historical balances, contact and attachment identity, active subscriptions,
deduplication and admin access. Abort on any discrepancy. Before new work the
old service may resume from its unchanged checkpoint. After any new financial
or native operation, stop both paths, preserve the new journal and reconcile
its delta with the owner before rollback. Never restore over new receipts or
reissue an unknown request. No production switch or rollback was performed.

### Read-only panel comparison

Repeat stage against the approved digest first. In the closed rehearsal directory
set the separate TOML database path to that directory's absolute candidate.sqlite,
and configure only the isolated native panel for inspection. Use private files
and the normal configuration root. The Telegram identity fields are required by
the TOML schema, but neither Telegram nor the merchant is contacted.

```sh
sui-bot inspect-native --config "$REHEARSAL_CONFIG" > native-review.json
```

This opens the staged database read-only, checks the checkpoint and compares
database fingerprints across the run. The native calls are GETs. Review counts
for missing owners, wrong or changed groups, unready groups and unmatched
clients. The link projection covers the current eligible audience only. It
counts differences, unmarked rows preserved, existing markers and exact
coincidences suppressed. It emits no client identifiers or raw links.
A failed or unstable read is an error. Re-run in a quiet window on the isolated
copy. Zero differences do not grant cutover approval.

The unknown-owner count is informational when desc has a valid TGID and a
recognized commercial marker. These clients can predate the local user
directory or have been created manually. Their membership requires no local
enrollment. The normal Telegram intake records their identity when they first
interact. Activation still rejects changed, unready or mismatched groups.

The optional instruction_pages field preserves ordered FAQ page identifiers.
Missing pages, URL targets, duplicates and invalid nonempty editable slots fail
the rehearsal. The report separates historical manual authorizations, verified
payments, applications, confirmed refunds, free changes and outstanding
applications. These counts can overlap. Do not add them together as revenue.
Contradictory charges, unproved qualifications or evidence later than the
export stop the import.

### Stability of native link inspection

Use a quiescent, isolated native copy. Inspection reads the ordered links of
each eligible card twice. The surrounding audits and both audience reads
compare the full observed membership by client ID, including name, creation
time, description (and hence owner), group, enable state, expiry and quota.
A difference in any of these fields or the ordered detail links aborts
the rehearsal even if all candidate counts are unchanged. List order,
traffic counters and online timestamps do not matter. This checks only
the returned observations. A later change or a change reverted between
observations can escape detection. Keep writes paused and rerun after edits. The
second read costs one additional native request per eligible card. The native comparison has a 300-second timeout. If inspection fails, verify that
the isolated copies are stable before rerunning. The output contains aggregate
counts and unapproved source identifiers. It never authorizes cutover.

Reference source HOTFIX166 `bot.py` (SHA-256) `3bd4e82e4e8bc915f8f0fa41e6e84ef4228c0c3884e6e12977f26b2557bca855`.
