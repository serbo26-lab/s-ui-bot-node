# Support lifecycle

[English](support.md) | [Русский](support.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Source and compatibility](#topic-1)
1. [Actor and privacy boundary](#topic-2)
1. [Atomic intake and state changes](#topic-3)
1. [History and delivery intent](#topic-4)
1. [Verification scope](#topic-5)
1. [Directory and displayed-message tracking](#topic-6)
1. [Incremental albums](#topic-7)
<!-- /contents -->

Status: domain operations, owner/admin directories, full-history publication,
create/reply/note forms, search and confirmed close/reopen flows are merged.
Dedicated API/Desktop and restart evidence is recorded in
[support-navigation.md](support-navigation.md) and
[support-publication.md](support-publication.md). Counterpart notices,
bounded automatic closure and original-input cleanup are merged and verified.
The shared local administrative profile entry and exact return are verified in
PR #36; that check did not cover commercial fields or migration. See
[customer-profile.md](customer-profile.md). Production is outside test deployment.

<a id="topic-1"></a>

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

No live import was verified here. See [migration](migration.md) for the implemented staging path. Its floating-point Unix
seconds need an explicit, verified conversion to the new UTC microseconds.
Import must retain ticket/message numbers, original field values and attachment
references, including album ordering. Duplicate active rows, inconsistent
status/waiting pairs or stale closure fields require a preflight discrepancy
report and source-preserving reconciliation, not silent normalization. Old
`support_ui_messages` presentation state must not be confused with history or
an incoming-message receipt. Production remains outside these tests.

<a id="topic-2"></a>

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

<a id="topic-3"></a>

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

Runtime wiring uses the existing dispatcher-owned support worker. Closure checks
run at startup and then no more than once per 30 seconds, with one bounded batch
per check. Restart resets only this poll schedule; persisted deadlines and domain
transactions prevent duplicate system events. A failed closure check retains
pending work and does not prevent independent sender or history recovery in the
same worker cycle. Cancellation still propagates during shutdown. This runtime
wiring passed CI/Sonar and real worker acceptance at `ad1831e`: a synthetic due
ticket closed, waiting-administrator and recent-answer tickets stayed active,
and a real service restart left exactly one system record and owner-only intent.
Original history and FAQ were preserved; fixtures were closed after acceptance.
The test panel was unchanged. Notification delivery is still separate from the
durable owner-only intent.

<a id="topic-4"></a>

## History and delivery intent

History uses owner-checked keyset pages of at most twelve visible messages.
It opens the latest page and returns each page chronologically. It does not
mark unseen messages read merely by querying history. Display/read watermarks
belong to the later application workflow.

Each public message creates one intent addressed to the counterpart audience;
auto-close addresses only the owner and notes create no notification. The
intent persists in the same commit as the message. The delivery worker resolves
current recipients, rechecks access and retains attempts/results without
reversing a saved message when rendering or sending fails. Known send receipts
precede controls and replacement cleanup. An unknown new send is retained as
ambiguous rather than claimed as exactly-once Telegram delivery or blindly
repeated. See [support-notifications.md](support-notifications.md) for the
delivery protocol, incoming refresh and dedicated acceptance scope.

<a id="topic-5"></a>

## Verification scope

Focused SQLite tests cover concurrent same/different-source creation,
changed-payload replay, owner isolation, role revocation, exact hourly
boundaries, active-ticket/reopen races, closed replies, internal notes,
48-hour deadlines, concurrent reply/auto-close, bounded continuation, durable
intent rollback, caption entities/media metadata and complete history paging.
A schema-5 upgrade preserves a formatted FAQ entry and a live FAQ draft.
Further UI, media, notification and restart evidence is recorded in the
specialized support documents. Complete migration rehearsal remains outstanding.

Initial domain verification: 350 tests passed at 97.32% statement/branch coverage,
including 49 support cases. Ruff and strict mypy passed. The domain-only
implementation was not yet connected to polling at that checkpoint.

<a id="topic-6"></a>

## Directory and displayed-message tracking

The directory exposes four filters: all, waiting for administrators (`open`),
waiting for the customer (`answered`) and closed. Ordering keeps that priority,
then descending public activity time and ticket ID. Notes and display receipts
do not change public activity. Pages contain at most ten tickets and use a
three-part keyset position. There is no global fifty-ticket cutoff. Query and
filter are explicit request inputs retained in durable screen state. The shared
owner/admin controller restores the same directory and its return path.

`#126` and `№126` search only a ticket number. A bare number returns all matches
by ticket number or owner TGID. Username lookup is exact and case-insensitive;
without `@`, literal subject substring search is also available. Subject search
uses Unicode case folding, including Cyrillic; `%` and `_` are literal. Message
bodies are not searched. All predicates, including search and paging, retain
the customer ownership condition. Administrators may inspect all tickets only
when the application has constructed a currently authorized administrative
actor.

Current usernames come from the shared customer registry. A known customer's
cleared username stays absent; the ticket's historical snapshot is used only
when there is no registry row. Renames never create another identity, and an
ambiguous username keeps all matching TGIDs. The original snapshot remains
unchanged for migration/history.

Migration 8 adds exact per-actor, per-message display receipts and directory
indexes. Querying a ticket, history or directory never records display. After
successful presentation the application must record only the public message
IDs and content revisions actually included in the delivered history page. A failed presentation
records nothing. No high-water mark implicitly clears unshown old or new
messages: opening an old page cannot clear a newer unseen reply. Repeated
recording is idempotent and keeps the first timestamp for the same revision.
Migration 9 retains old receipts at revision one. A newer album revision stays
unseen until that exact or a later revision has been presented; an older screen
cannot clear it or regress a newer receipt. Future revisions are rejected.
Notes cannot be
recorded as public display, and mixed/foreign-ticket batches fail atomically.

Administrative counters include public customer messages from another sender;
customer counters include public administrator replies from another sender.
Internal notes, own messages and system events do not increment those counters.
System events still appear in history; automatic closure retains its separate
owner-only notification intent. Each administrator has independent receipts.
This tracks what the bot successfully displayed, not proof that a human read
the message in a Telegram client. Legacy display evidence requires a separate
verified import; this migration does not fabricate previous views.

At the schema-8 component boundary, twenty-seven focused cases covered 65-ticket complete pagination, status/time/ID
ordering, filter/query retention, owner isolation, exact ticket/TGID searches,
renamed/removed/ambiguous usernames, Unicode/literal subject search, private
notes and exact display receipts. A schema-7 upgrade preserves the current FAQ
input and existing support state/history. Its full local suite passes 427 tests
with 97.48% statement/branch coverage; Ruff, formatting and strict mypy pass.
That component was not deployed independently. The later durable publisher now
records these receipts only after confirmed presentation; see
[support-publication.md](support-publication.md).

<a id="topic-7"></a>

## Incremental albums

See [support-albums.md](support-albums.md) for transaction boundaries, original
part retention, late-file behavior and revision-scoped source-message receipts.
Album enrichment updates the message's presentation projection; the original
parts remain append-only. It does not create another public reply or notification.
