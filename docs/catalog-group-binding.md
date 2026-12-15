# Confirmed native group selection

An offer selects one existing native group by exact name and a local panel
configuration key. The panel owns its nodes, IP configuration and enforcement.
The bot neither creates groups nor registers clients for this selection.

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
