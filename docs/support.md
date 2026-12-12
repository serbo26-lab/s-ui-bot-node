# Support lifecycle

Status: persistence and domain operations under development. The Telegram
support screens, delivery worker and production import are not yet wired.
The test deployment still shows the explicitly synthetic support prototype.

## Source and compatibility

The legacy support initializer and posting helpers in `hotfix166/bot.py`
(lines 6444-6514 and 6646-6728), together with the focused support audit 27,
were inspected for this feature. Actual source confirms `open/admin`,
`answered/user` and `closed/closed` state pairs, ticket TGID ownership,
separate internal notes and stored Telegram attachment references. The agreed
requirements retain one active ticket, hourly creation/user-reopen limits,
explicit reopening and the same supported media. They add automatic closure
after 48 hours waiting for a user following a public administrator reply.
Private Telegram topics and quick-response templates are excluded.

Inspected source SHA-256:
`3bd4e82e4e8bc915f8f0fa41e6e84ef4228c0c3884e6e12977f26b2557bca855`.
The legacy file and production data were not modified.

Migration 6 adds support tables to the new bot database. Ticket and message
field names retain their legacy meanings: IDs, owner TGID, username snapshot,
status, waiting party, subject, dates, sender role, note flag, original text
and attachment metadata. Native entities are stored alongside original text
using the shared content codec. Nullable historical subject/closure time remain
representable; current operations still save actual dates. Files stay in
Telegram; no bytes, download worker or alternate object storage is introduced.

The legacy support database has not been imported. Its floating-point Unix
seconds need an explicit, verified conversion to the new UTC microseconds.
Import must retain ticket/message numbers, original field values and attachment
references, including album ordering. Duplicate active rows, inconsistent
status/waiting pairs or stale closure fields require a preflight discrepancy
report and source-preserving reconciliation, not silent normalization. Old
`support_ui_messages` presentation state must not be confused with history or
an incoming-message receipt. Production remains outside these tests.

## Actor and privacy boundary

The application constructs `Actor` after checking the actual configured
administrator role. The domain does not trust a role parsed from callback or
message payload. Customer reads and all mutations verify stored TGID ownership;
foreign and missing tickets share one unavailable error. Administrators may
inspect any ticket. Customer history excludes notes before pagination.

A public reply in an administrator's own customer ticket is still a user
message. An explicitly requested internal note requires administrative rights
and text content. Notes may be added to a closed ticket; public replies may
not reopen one implicitly. Role revocation is checked before a stored incoming
message receipt is replayed.

## Atomic intake and state changes

Creation, first message, lifecycle event, incoming receipt and delivery intent
share one `BEGIN IMMEDIATE` transaction. The active-ticket check and 3,600-second
creation cooldown happen there, not only in the UI. A unique partial index
also enforces one `open`/`answered` ticket per user. Reopen applies the same
active-ticket invariant, checks closed state and the per-ticket user cooldown
atomically. Administrators are exempt only from the user reopening cooldown.

The application supplies a stable source key for each Telegram message or
album. A receipt records actor, source key, canonical payload hash and original
ticket/message result. Identical replay returns that result, including after
restart or later closure; changed content/source-key reuse conflicts. Payload
hashes include native entities and retained attachment metadata. Current role
and ownership are checked before a reply receipt can be read. Receipts have no
automatic purge until a retention policy is explicitly defined.

Public administrator replies select `answered/user` and start a new 48-hour
deadline. User replies select `open/admin` and cancel that deadline. Notes
increment revision but change neither public activity time nor deadline.
Explicit close/reopen require the displayed ticket revision, preventing an old
close button from hiding a new answer. Lifecycle events retain actor and time.

Automatic closure processes at most 128 due tickets per transaction. It selects
only `answered/user` with a known public-admin reply timestamp at least 48 hours
old. Selection and closure occur under the write lock, so a recorded user reply
cannot be overwritten by a stale background read. Closure saves a visible
system event and an owner-only delivery intent. The stored event key
`support.event.auto_closed` will resolve through SQL content when history is
rendered. Notes, views and notifications never move this deadline. Historical
rows with no verified deadline are not assigned a fabricated one.

## History and delivery intent

History uses owner-checked keyset pages of at most twelve visible messages.
It opens the latest page and returns each page chronologically. It does not
mark unseen messages read merely by querying history. Display/read watermarks
belong to the later application workflow.

Each public message creates one intent addressed to the counterpart audience;
auto-close addresses only the owner and notes create no notification. The
intent persists in the same commit as the message. This establishes recoverable
work, but does not yet deliver Telegram notifications, claim work or prove
exactly-once Telegram delivery. The subsequent delivery worker must resolve
current recipients, recheck access and retain attempts/results without
reversing a saved message when rendering or sending fails.

## Verification scope

Focused SQLite tests cover concurrent same/different-source creation,
changed-payload replay, owner isolation, role revocation, exact hourly
boundaries, active-ticket/reopen races, closed replies, internal notes,
48-hour deadlines, concurrent reply/auto-close, bounded continuation, durable
intent rollback, caption entities/media metadata and complete history paging.
A schema-5 upgrade preserves a formatted FAQ entry and a live FAQ draft.
Live support UI, real media rendering, notification retries and migration
rehearsal remain required before this scenario is complete.

Local verification: 350 tests pass at 97.32% overall statement/branch coverage,
including 49 support cases. Ruff and strict mypy pass. The implementation is
not deployed or connected to polling in this PR.
