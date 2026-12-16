# Expiry reminders

## Current implementation boundary

The candidate implements the read-only current-recipient calculation. It does
not start a worker, register a Telegram screen, send a reminder, modify native
access or introduce a panel API. F28 is Code implemented, not Connected or
Verified on the stand. This is not a production-ready reminder replacement.

`ReminderSource` reads native clients once for each observation. It shares the
same validated native identity and commercial marker recognition as subscription
cards. A positive TGID and a recognized commercial PLAN are sufficient; manually
created matching access is equal to purchased access. Empty/unrecognized desc
and old TEST records are excluded. New trials require a current genuinely issued
grant and exact native ID, Name and desc correlation through the existing trial
reader. Neither payment provenance nor a second panel registry is introduced.

The catalog and latest issued grants are checked again after the native read.
A changed local basis, failed panel observation, duplicate native ID or invalid
native fact is an explicit error. It cannot produce a successful empty queue.
The panel observation is not cached, and native expiry is not copied into an
authoritative access ledger. This component appends no migration.

## Schedule and eligibility

One policy defines paid/trial switches and four stable pre-expiry identities.
Their defaults are three days, two days, one day and twelve hours. Intervals
must be positive, unique and strictly descending, including disabled stages;
invalid input is rejected without implicit sorting or coercion. Each pre-expiry
stage has its own switch. Expiry is a fixed fifth event. Unlimited clients are
excluded. Comparisons use integer UTC microseconds against native expiry seconds.

Only the nearest applicable enabled stage is selected. Earlier missed stages
are never reconstructed. A finite paid client receives reminders regardless of
enable or traffic quota. Any recognized paid right with an unexpired or unlimited
term suppresses that owner's pre-expiry trial reminders, even if the paid
reminder type or native client is disabled. At trial expiry the calculated item
is informational when that paid right remains; it must not offer another purchase.

The queue is computed now, not a calendar of future jobs. Rows retain full names
and sort by expiry, full name, client ID and owner. Pagination belongs to the
shared presentation layer and is not implemented by truncating source names.

## Delivery identity

The queue reads the existing Telegram delivery store under `expiry_reminder`.
The stable reference is a hash of the configured panel key, client ID, current
owner, exact expiry and stage identity. Changes to display names, tariff labels,
type or configured interval do not create another reference. A changed expiry
starts another cycle. No independent mutable sent/failed flag is maintained.

Confirmed, ambiguous, failed, partially completed and currently claimed jobs
are excluded from a fresh-send queue. A wholly unattempted ready job remains
visible. Bounded SQL batches use parameterized JSON references and the existing
scope/reference index. Reading the queue never claims, retries, resets or deletes
an existing delivery. A reference alone does not assert delivery or reading.

## Remaining agreed scenario

Connect SQL policy editing and shared confirmation forms; exact formatted SQL
templates and preview; the administrative overview, eight-row current queues,
sent/error histories and statistics. Add the explicitly confirmed Check and send
action and automatic pass through one shared delivery admission path. Refresh
must remain read-only. Recheck current owner, expiry, stage, switches and paid
suppression immediately before delivery, and defer failed observations rather
than sending cached facts. Preserve ambiguous outcomes without blind resend.

The future admission path must distinguish an unsent invalidated decision from
a confirmed or ambiguous send; it must not permanently consume a stage merely
because a read failed, or reopen a successful stage after a policy change.
SQL content/native entities and existing empty/edited/deleted values must use
the shared editor and seeding rules. CTA actions must use the actual access
identity and current commercial/menu policy, not arbitrary template callbacks.

Legacy reminder history import remains part of F32. Exact v2 expiry identities
and approximate legacy marks need separate evidence; approximate history cannot
be silently promoted to exact deduplication. No live cutover is accepted before
that preservation/reconciliation and actual Telegram/panel, error, repeat and
restart acceptance. Native reads and Telegram sends cannot form one transaction;
the remaining cross-system race and unknown-response limits must stay explicit.
