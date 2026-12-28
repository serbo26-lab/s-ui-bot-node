# Confirmed native group selection

[English](catalog-group-binding.md) | [Русский](catalog-group-binding.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [WARP profiles](#warp)
1. [Read and confirmation boundary](#topic-1)
1. [Storage and upgrade](#topic-2)
1. [Recover an interrupted tariff move](#topic-3)
<!-- /contents -->

An offer selects one existing native group by exact name and a local panel
configuration key. The panel owns its nodes, IP configuration and enforcement.
The bot neither creates groups nor registers clients for this selection.

<a id="topic-1"></a>

## Read and confirmation boundary

`GroupReader.group_facts(name)` returns current configured node membership and
native group/default IP policy. Preview validates the real administrative
navigation source and expected draft revision before and after the network read.
Public offer metadata stays independent of the technical group name. Available
zero nodes and explicit unlimited policy are valid; unknown facts are not replaced
with those values. Forms expire within an hour and cannot outlive their source.

Save rereads the exact reviewed projection, including actual node identities
rather than only their count. A change retains the preview for a new review.
Mapping replacement, parent revision, receipt, input completion and update ordering
commit together in the bot database. `FormSessions` retains duplicate/concurrent
save recovery, newer-input protection, cancellation and ownership checks. A saved
receipt can recover a concurrent failed read only for that same confirmed form.
No network I/O runs inside the local write transaction.

The observed content hash is not a native monotonic version, compare-and-write
lock, historical ABA proof or cross-request atomic snapshot. Later publication,
checkout and native application must revalidate their own current facts. The
ordinary native API cannot supply cross-system atomicity by a local hash.

<a id="topic-2"></a>

## Storage and upgrade

Bot migration 35 appends native selection/form tables. Migrations 1–34 and prior
rows remain intact. Historical opaque profile bindings and reviews are preserved
as history; no profile ID is guessed to be a native group name. The administrator
selects a native group in the new catalog configuration before publishing it.
This is commercial catalog configuration, not subscription registration or a
rewrite/rebinding of any existing panel client. Recognizing an existing paid
access still depends only on current valid TGID and configured desc markers.

The panel schema, client records and native reset/enforcement behavior remain
unchanged. This component grants no payment, trial history or technical access.
Live-offer technical remapping requires its separate reconciliation workflow.

<a id="topic-3"></a>

## Recover an interrupted tariff move

When a process stops between a panel edit and recording its response, the
affected item stays claimed. Other items can progress. Restart the service
first to let normal reconciliation process any saved receipts.

For a remaining claimed move, stop intake and workers, take a consistent
backup and review the intended group and current owner privately. Use the
local queue index from the following read-only query on the bot database.

```sql
SELECT m.id FROM access_maintenance m
WHERE m.transfer_id IS NOT NULL AND m.phase = 'claimed'
  AND NOT EXISTS (SELECT 1 FROM native_edit_receipts WHERE maintenance = m.id);
```

On the service host, use the same private configuration, absolute file paths,
Linux network namespace and database as the bot. Set CONFIG and ITEM locally.
The command requires the conditional client API. It acquires both service
locks and reads the panel without starting Telegram.

```sh
sui-bot reconcile-transfer --config "$CONFIG" --item "$ITEM"
```

Only `target_observed` with the exact current binding, group membership,
client identity, ownership, preserved counters and original transfer target
allows confirmation. Inspect the result. To retire that single queue item,
set DIGEST to the returned SHA-256 and run the command again.

```sh
sui-bot reconcile-transfer --config "$CONFIG" --item "$ITEM" --sha256 "$DIGEST"
```

Confirmation repeats the reads. A changed client revision invalidates the
digest, including a change in usage. The only write changes the bot queue
item to `superseded`. The stored target and approval remain available.
No panel edit or payment occurs. No receipt is added and the result does
not attest who performed the move. A card originally outside the approved
source group, a changed owner, an unknown destination, an existing receipt
or an unresolved commercial operation requires separate investigation.
Do not reset a claim to pending. Restart the original single service after
review and check the remaining queue.

<a id="warp"></a>

## WARP profiles

1. Create profiles in S-UI and configure their routing and registration policy there.
   Verify that the token can read `GET warp/profiles` and that the panel supports
   `clientForSave` and `saveClientIfCurrent`. Enable `conditional_client_writes`
   in the bot panel configuration. Run the normal schema and content upgrade.
2. Open **🌐 Профили WARP** on each offer and separately in trial settings.
   Select one or more tags and save. Clear and save to stop assigning profiles.
   A trial has its own selection even when it uses a paid offer as its basis.
3. To update existing clients, choose **Обновить действующие подписки**.
   Review the list and counts before confirming. The bot checks recognized clients
   in the bound group, skips busy or unchanged cards and reads back each write.
   Review again after a conflict or partial result. Saving alone never runs a batch.

New purchases and trials send the selected IDs in `warp_profiles` with the native
create request. Conversion and plan changes use the destination policy at application.
Renewals omit the field. A missing or renamed selection requires review before issue.
A profile assignment confirms membership only. Check registration separately in S-UI.

The bot retains ID and tag per panel and scope. On an existing client it keeps
IDs outside the last confirmed bot additions, including any selection already
present before the first update. Clearing the last managed ID sends an explicit
empty array only when no other assignments remain. S-UI cannot identify a manual
detach and reattach of the same ID between reads. Treat such an ID as managed.
The bot checks client ID, creation time and a digest of the name before using
a receipt. A reversible plan change restores the prior set only when the current
set still matches the recorded result. Otherwise a refund needs review.
