# Expiry reminders

[English](expiry-reminders.md) | [Русский](expiry-reminders.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Accepted assembled boundary](#topic-1)
1. [Current implementation boundary](#topic-2)
1. [Checked read component](#topic-3)
1. [Administrative queue candidate](#topic-4)
1. [Confirmed policy editor candidate](#topic-5)
1. [Schedule and eligibility](#topic-6)
1. [Delivery identity](#topic-7)
1. [Assembled delivery candidate](#topic-8)
1. [Commercial actions](#topic-9)
1. [Remaining acceptance](#topic-10)
<!-- /contents -->

<a id="topic-1"></a>

## Accepted assembled boundary

Revision `de663c6` passed the full existing Actions workflow, both required checks
and strict Sonar with zero unresolved findings and an OK gate. One isolated
schema-43-to-44 activation preserved all 71 earlier bot tables and their data,
migration checksums, SQL content and the previous profile. Native clients, full
schema and panel service were unchanged. Applied migrations 1–44 are immutable.

One combined actual Telegram and stand pass covered an automatic paid notice,
confirmed text and bound-control receipts, sent history/statistics, repeated
manual confirmation without a duplicate, grouped paid/trial templates, invalid
variable rejection and all five variables with native bold formatting. A draft
and its callbacks survived a real restart; cancellation restored the unchanged
source and exact template group. The informational trial-expiry variant rendered
without issuing or adopting a trial.

A bounded unavailable native-API fixture produced an explicit unavailable queue
and a failed manual run with unknown candidates, never a successful zero. Its
exact configuration was automatically restored; normal controls recovered the
queue, run/error histories and statistics. The finished rehearsal retained the
original policy and every notice text, had one confirmed notice generation with
no duplicate after restarts, contacted only the allowed test recipient and
returned to the same administrator menu. There was no separate deployment or
live acceptance of each internal helper.

This evidence covers administration and paid reminder delivery at that revision.
Renewal and purchase actions have since been connected and checked offline.
Live delivery with those actions, late clicks, the new-trial lifecycle and
legacy reminder-history cutover still need acceptance.

<a id="topic-2"></a>

## Current implementation boundary

The assembled candidate connects the administrative queues, confirmed schedule
editing, eleven notice templates, a confirmed manual pass, the automatic worker,
delivery/error histories and statistics. It does not modify native access or
introduce a panel API. The [acceptance register](acceptance.md) lists F28
as Connected.

`ReminderSource` reads native clients once for each observation. It shares the
same validated native identity and commercial marker recognition as subscription
cards. A positive TGID and a recognized commercial PLAN are sufficient; manually
created matching access is equal to purchased access. Empty/unrecognized desc
and old TEST records are excluded. For new trials, the trial reader matches the
latest issued grant against the native client ID, name, description and positive
creation timestamp. A missing or mismatched timestamp excludes the trial.

The catalog and latest issued grants are checked again after the native read.
A changed local basis, failed panel observation, duplicate native ID or invalid
native fact is an explicit error. It cannot produce a successful empty queue.
The panel observation is not cached, and native expiry is not copied into an
authoritative access ledger. Bot migration 42 appends one shared policy row;
applied definitions 1–41 and the panel schema are unchanged.

<a id="topic-3"></a>

## Checked read component

Revision `6bc6654` passed the full existing Actions workflow, both required
checks and strict Sonar with zero unresolved findings and an OK gate. Its
checked wheel was then imported in an isolated read-only process on the stand,
using the test bot's existing dependencies without installing or activating it.
Three actual native GET observations exercised stable repeated queue reads and
disabled-type exclusion. SQLite was opened read-only; no sender was constructed.
Native clients/full schema/service, previous profiles and the running bot's PID
and code were preserved. No new trial was issued or adopted. This is native-read
component evidence, not actual Telegram or complete F28 acceptance.

<a id="topic-4"></a>

## Administrative queue candidate

The existing text directory delegates one additional entry through the shared
administrative navigation. Overview, type queues, eight-row pages, refresh and
back reuse the same bound message and source contexts. A failed native read,
missing panel or changed policy produces an unavailable notice, never a zero
queue. Counts and rows use the same observation. Refresh neither enqueues nor
claims work. Full names use shared text pages; TGIDs use the shared native user
link. No separate user profile or inline raw-identifier callback is introduced.

The policy is read from the single bot-owned settings row, without recreating
missing or invalid data. New SQL copy uses normal
preserve-existing seeding. The schema-40-to-41 regression is explicitly bounded
to its historical target; the new 41-to-42 case verifies every prior table, row,
definition and checksum independently. Local dispatcher cases exercise paging,
errors/recovery, current SQL policy/copy, role rejection, restart/current-page
clamping, long native text and exact return.

Revision `f97a2bb` passed both required checks, full Actions and strict Sonar with
zero unresolved findings and an OK gate. Its isolated schema-41-to-42 deployment
preserved all 69 earlier tables, rows, migration checksums, SQL content and the
previous profile/configuration. Native clients, full schema and panel service were
unchanged. Applied migrations 1–42 are now immutable.

Actual Telegram covered overview, paid queue, empty new-trial queue, repeated
read-only refresh, retained queue refresh after a real restart, and same-message
return through the original text directory to the administrator menu. A bounded
invalid API-path fixture produced an explicit unavailable notice, never a false
zero; its exact configuration was automatically restored, and actual refresh
recovered the current queue. The private rehearsal finished with original roles
and configuration, zero new grants/reminder jobs, and native/previous-profile
preservation. This accepts the read-only administrative boundary. Eight-row and
long-name branches have composed coverage; their full live acceptance and the
complete reminder lifecycle remain outstanding. F28 stays Connected.

<a id="topic-5"></a>

## Confirmed policy editor candidate

Settings opens from the reminder overview even when native observations are
unavailable. The two type switches apply to their complete reminder lifecycle.
Four separately selectable pre-expiry cards retain stable identities and expose
an enabled switch and explicit day/hour interval input. The expiry event cannot
be edited. Stored intervals that are not whole days or hours display exact
seconds; the interface does not round them into a different schedule.

Each decision captures the exact source, expected policy revision, full prior
policy and validated draft. Input, preview, edit again, cancel and confirmation
reuse the existing input coordinator and durable form sessions. Shared confirmed
form navigation also serves trial settings; no parallel save/cancel mechanism is
introduced. Confirmation checks the original policy and revision, updates the
single settings row, records the save receipt and ends input in one immediate
bot transaction. A concurrent administrator invalidates a stale preview. A saved
receipt cannot reapply an earlier switch after a later edit.

Migration 43 appends pending forms and receipts only. Applied migrations 1–42,
the existing policy values, SQL content and delivery history are preserved. No
native client, expiry, trial grant or money record is edited. Local application
checks cover both units, stage/type switches, strict ordering with disabled
stages, confirmation/cancel/edit, restart, repeated/concurrent saves, stale
administrators, role loss, input ordering, transactional rollback, exact source
return and preservation on upgrade.

PR #90 revision `c30e1f0` passed the full existing Actions workflow, both required
checks and strict Sonar with zero unresolved findings and an OK gate. The isolated
42-to-43 upgrade preserved all 70 earlier bot tables/data, checksums and SQL
content; the previous profile and native clients/full schema/service were unchanged.
Applied migrations 1–43 are immutable.

Actual Telegram covered explicit day/hour prompts, invalid order without a saved
change, cancellation to the original stage, preview retained over a real restart,
confirmation after restart, both type-switch round trips, one stage-switch round
trip, repeated refresh and exact source return through Texts to the administrator
menu. Disabling paid reminders made the native-read queue empty; restoring them
restored the current recipient. All original policy values were restored. The
finished rehearsal has no pending input, grant or reminder job and preserves the
previous profile and native data. This accepts the schedule editor component,
not the complete F28 lifecycle.

<a id="topic-6"></a>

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

The customer reminder and its preview render `{subscription_name}` with the same
short label as the subscription card. Staff queue and history rows keep the full
name for lookup.

<a id="topic-7"></a>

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

<a id="topic-8"></a>

## Assembled delivery candidate

Bot migration 44 appends frozen notice generations, leased run records and their
associations. It changes no earlier definition or native schema. Each generation
references the shared send/control jobs; their receipts determine delivery state.
There is no second mutable success flag. A fixed-reference receipt from earlier
work also blocks generation admission rather than being bypassed.

Manual confirmation requests one durable run; repeated confirmation preserves
that request. Scheduled observations use five-minute slots. Both enter one leased
pass, with at most 32 admitted recipients per pass and current allowed-actor and
bot-restriction checks. A revoked administrator cannot start its queued manual
pass. Failed observations record failure without invented zero counts. Run lease
expiry is recorded as interruption; a stale owner cannot publish its completion.

A matching panel TGID identifies the subscription owner. Reminder delivery
also requires an existing bot customer with no newer evidence of messaging
failure than the last private contact or successful send. Both intake modes
check this before admission and again before dispatch. Imported customers
retain their original availability evidence even when first contact is
unknown. Panel markers alone never enroll people. An unavailable recipient
can become eligible after fresh evidence. Manual checks use the same policy.

Native owner, expiry, nearest stage, kind, current policy, paid-trial suppression,
template revision and actor permissions are checked again before each API entry.
Frozen text derives remaining time from its preparation observation. A wholly
unattempted plan older than one minute is invalidated and recomputed rather than
sent with an old countdown. Native reads and Telegram sends cannot commit
atomically: a native edit immediately after the final observation is an explicit
remaining external race, not an exactly-once guarantee.

An invalidated generation can be replaced only with affirmative unsent evidence:
no confirmed step, inflight claim or unknown result. Known rate-limit attempt
counts and deadlines carry forward. Shared preflight failures return the unused
attempt through exact lease CAS; recovered or finished work cannot be rewritten.
After preflight, the runner rechecks its lease before entering Telegram. Unknown
new-send outcomes and partial sends retain their receipts and never create a new
generation. Missed stages are not reconstructed.

Owner-bound controls are installed only after every text step has a verified
message receipt. Support notices reuse the same extracted binding helper.
Expired control contexts are retired without repeating confirmed text.
Each notice offers subscription navigation and Close. Eligible notices also
offer a [commercial action](#commercial-actions).

Read-only history/statistics derive from the same shared receipts and run facts.
Counts distinguish confirmed text, pending work, errors/ambiguity, invalidated
unsent decisions and unsuccessful observations. A run's completion does not mean
all its delivery attempts succeeded, and confirmed delivery does not prove reading.

All eleven notice slots use the SQL editor and the
[shared reminder renderer](reminder-rendering.md). Templates control text and
formatting. The application chooses which actions to offer. Refresh is read-only.

<a id="topic-9"></a>

## Commercial actions

When checkout and the panel are configured, the delivery worker evaluates
the current feature flags and reminder type.

- A paid reminder offers `renew` when renewal is enabled and the subscription
  falls within the configured renewal window. It opens renewal options for
  that specific card.
- A new-trial reminder offers `buy` when the catalog is enabled and at least
  one published offer has an enabled period. It opens the current catalog.
  Informational trial-expiry notices omit this action.

On a commercial click, the controller checks the recipient and client ID
against the stored notice generation. It rechecks eligibility, current native
ownership, policy, stage, template revision and the available action. A stale
action cannot proceed. Neither button submits a payment.

<a id="topic-10"></a>

## Remaining acceptance

Verify actual Telegram delivery and late clicks for both actions on the test
stand. Include changed ownership, expired eligibility, disabled features,
repeated clicks, restarts and overlapping manual and scheduled runs. Check
that a failed observation leaves an unsent stage eligible and that a policy
change cannot reopen a confirmed or ambiguous send.

Before cutover, reconcile [legacy reminder history](migration.md) under F32.
Only matching expiry and stage identities may suppress duplicate delivery.
Review approximate or unmatched historical evidence separately.
