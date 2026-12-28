# Historical implementation ledger

[English](implementation-ledger.md) | [Русский](implementation-ledger.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
<details>
<summary>Contents</summary>

1. [Customer restrictions during checkout](#topic-1)
1. [Legacy payment attempt evidence](#topic-2)
1. [Current roles, startup and integration evidence](#topic-3)
1. [CI wheel for the tested source tree](#topic-4)
1. [Atomic verification of a staged candidate](#topic-5)
1. [Direct messages across a test-profile restart](#topic-6)
1. [Guarded and legacy native runtime profiles](#topic-7)
1. [Native command evidence in migration 63](#topic-8)
1. [Fresh payment evidence in reviewed exports](#topic-9)
1. [Offline upgrade through schema 62](#topic-10)
1. [Expiry dispositions in order history](#topic-11)
1. [Catalog readiness](#topic-12)
1. [Historical payment units](#topic-13)
1. [Conditional source approval](#topic-14)
1. [2026-12-16: assembled reminder delivery candidate](#topic-15)
1. [2026-12-16: shared reminder text editor candidate](#topic-16)
1. [2026-12-16: confirmed reminder schedule acceptance](#topic-17)
1. [2026-12-16: confirmed reminder schedule candidate](#topic-18)
1. [2026-12-16: administrative reminder read acceptance](#topic-19)
1. [2026-12-16: administrative current-reminder queues](#topic-20)
1. [2026-12-16: current reminder-recipient calculation](#topic-21)
1. [2026-12-16: administrator trial settings acceptance completed](#topic-22)
1. [2026-12-16: customer restriction stand acceptance completed](#topic-23)
1. [2026-12-16: confirmed administrator trial settings candidate](#topic-24)
1. [2026-12-16: partial restriction stand acceptance and copy corrections](#topic-25)
1. [Customer bot-restriction candidate](#topic-26)
1. [New trial completion and repeat candidate](#topic-27)
1. [New trial first-issuance candidate](#topic-28)
1. [Administrative user directory candidate](#topic-29)
1. [Direct administrative message candidate](#topic-30)
1. [Native subscription card stand acceptance and link candidate](#topic-31)
1. [Commercial marker recognition bootstrap](#topic-32)
1. [Current checkpoint](#topic-33)
1. [Live prototype checkpoint](#topic-34)
1. [Panel read adapter checkpoint](#topic-35)
1. [Customer registry checkpoint](#topic-36)
1. [Formatted-content delivery checkpoint](#topic-37)
1. [Next application work](#topic-38)
1. [Concurrent initialization correction](#topic-39)
1. [Durable navigation checkpoint](#topic-40)
1. [FAQ tree checkpoint](#topic-41)
1. [FAQ browser checkpoint](#topic-42)
1. [FAQ editing transaction checkpoint](#topic-43)
1. [First administrative FAQ scenario](#topic-44)
1. [FAQ visibility, ordering and deletion](#topic-45)
1. [Telegram customer observation](#topic-46)
1. [Panel contract handoff](#topic-47)
1. [Support lifecycle checkpoint](#topic-48)
1. [Shared input coordination](#topic-49)
1. [Repository data correction](#topic-50)
1. [Support directory checkpoint](#topic-51)
1. [Support media input checkpoint](#topic-52)
1. [Native media rendering checkpoint](#topic-53)
1. [Incremental support albums checkpoint](#topic-54)
1. [Support input forms checkpoint](#topic-55)
1. [Shared navigation input policy](#topic-56)
1. [Durable Telegram delivery checkpoint](#topic-57)
1. [Support presentation builders](#topic-58)
1. [Support publication integration in progress](#topic-59)
1. [Support message workflow in progress](#topic-60)
1. [Support search and lifecycle in progress](#topic-61)
1. [Support recovery scheduling in progress](#topic-62)
1. [Support display choice in progress](#topic-63)
1. [Inline support reply in progress](#topic-64)
1. [Runtime support closure in progress](#topic-65)
1. [Counterpart notification delivery in progress](#topic-66)
1. [Support notification acceptance](#topic-67)
1. [Original input cleanup in progress](#topic-68)
1. [Original input cleanup acceptance](#topic-69)
1. [Shared profile preparation](#topic-70)
1. [Shared screen replacement acceptance](#topic-71)
1. [Shared administrative profile implementation](#topic-72)
1. [Local profile and support return acceptance](#topic-73)
1. [Administrative catalog metadata implementation](#topic-74)
1. [Administrative catalog metadata acceptance](#topic-75)
1. [Independent period editing implementation](#topic-76)
1. [Independent period acceptance](#topic-77)
1. [Panel group projection coordination](#topic-78)
1. [Confirmed draft group binding implementation](#topic-79)
1. [Welcome acceptance](#topic-80)
1. [2026-12-14: durable callback intake candidate](#topic-81)
1. [2026-12-14: independent provider reconciliation](#topic-82)
1. [2026-12-14: explicit payment runtime candidate](#topic-83)
1. [2026-12-14: payment runtime delivery and native acceptance](#topic-84)
1. [2026-12-14: local unsent-order closure candidate](#topic-85)
1. [2026-12-14: verified closure and late-money candidate](#topic-86)
1. [2026-12-14: lifecycle delivery and explicit panel ownership candidate](#topic-87)
1. [2026-12-15: native command boundary and bot protocol adapter](#topic-88)
1. [2026-12-15: unchanged-panel architecture reassessment](#topic-89)
1. [2026-12-15: clarified membership and native read replacement](#topic-90)
1. [2026-12-15: accepted native read boundary and group observations](#topic-91)
1. [2026-12-15: compatible native purchased targets](#topic-92)
1. [2026-12-15: native catalog selection and runtime candidate](#topic-93)
1. [2026-12-15: accepted native catalog replacement](#topic-94)
1. [2026-12-15: catalog-backed paid subscription read component](#topic-95)
1. [2026-12-15: native integration disposition and acceptance accounting](#topic-96)
1. [2026-12-16: assembled reminders accepted; broadcasts connected](#topic-97)
1. [2026-12-16: broadcast follow-up accepted; Telegram proxy block connected](#topic-98)
1. [2026-12-17: independent business-monitoring data component](#topic-99)
1. [2026-12-17: business-monitoring candidate assembled](#topic-100)
1. [2026-12-17: publication follow-on read component](#topic-101)
1. [2026-12-17: reviewed native catalog visibility connected](#topic-102)
1. [2026-12-17: monitoring report accepted on Telegram Desktop](#topic-103)
1. [2026-12-17: published and hidden tariffs can be edited](#topic-104)
1. [2026-12-17: catalog order and checked removal connected](#topic-105)
1. [2026-12-16: combined proxy boundary accepted; external input started](#topic-106)
1. [2026-12-17: external-source download, last-good check and ownership components](#topic-107)
1. [Integrated cloud candidate](#topic-108)
1. [Customer and staff commerce](#topic-109)
1. [Existing paid card lifecycle](#topic-110)
1. [PR 105 static-review corrections](#topic-111)
1. [Console privacy during startup and polling](#topic-112)
1. [Native identity of issued trials](#topic-113)
1. [Native save and post-commit refresh](#topic-114)
1. [Reminder recipients on startup](#topic-115)
1. [Payment register recovery](#topic-116)
1. [Acceptance follow-up for support and subscription displays](#topic-117)
1. [Native source preview after concurrent edits](#topic-118)

</details>
<!-- /contents -->

**Panel diagnostics.** Seven simulated failures exercise the private formatter, the retry classification and single-attempt delivery without recording request values. Existing write tests cover uncertainty after a command.

> This record preserves revision-specific observations, including superseded designs, deployment limits and retired estimates. Entries are not ordered by release. For the integrated revision, use [status](status.md), [panel contract](panel-contract.md), [acceptance](acceptance.md) and the [operating guide](operations.md).

<a id="topic-1"></a>

## Customer restrictions during checkout

**Payment incident follow-up.** The bot now retries delayed observations,
flags verification conflicts in the payment directory and delivers private
staff alerts. Synthetic tests cover restarts, failed preflight reads, wrong
recipients, expired changes, recovered purchases and delayed native edits.
See [payment supervision](operations.md#rehearse-upgrades-and-recovery).

**Late renewals.** The [renewal worker](settlement-and-renewal.md) now checks the full sequence of intervening paid renewals. Tests cover three receipts in different orders, replay, a stale observation, changed lifetime usage and an earlier dispute.

**Paid edits during suspension.** [Existing access](existing-access.md) checks the pause version and supports a separate administrator decision before the first command. Tests in `tests/test_paid_pause.py` and `tests/stand/test_renewal_settlement.py` cover stale approvals, replay and the legacy API boundary. No live Telegram sign-off.

An administrator can restrict a customer while a confirmation is waiting for
the panel. New purchase, renewal and plan change orders check the latest
restriction inside the write transaction. The first invoice send and both
trial reservation and first native dispatch have the same check. A denial
returns the existing SQL notice. A promoted administrator's exemption applies
only to that actor's authenticated update.

The first committed dispatch claim separates a new request from an attempt
that might already have reached the provider. A later restriction cannot
erase that attempt, reverse a receipt or interrupt fulfilment. Reopening an
issued invoice preserves its original result. Blocking a user does not edit
native access.

<a id="topic-2"></a>

## Legacy payment attempt evidence

The adapter now carries payment method labels on their original events.
Focused extraction and stage tests preserve distinct attempts, reject stale
reviews and replay earlier business-v1 records with no label. Rebuilding an
older synthetic candidate reproduced its logical digest. Re-extraction with
reviewed event labels kept the same business totals. The historical owner
archive and effective settings still require independent reconciliation.

<a id="topic-3"></a>

## Current roles, startup and integration evidence

The runtime guides now distinguish ordinary prototype participants from
administrators and document automatic work after loading an older database.
The two adapter profiles passed 19 local HTTPS cases each on bot `b9063f7` with
panel `e58d1d75` and frontend `fd74cfd8`. The packaging steps from `dd15670`
also passed in an isolated local clone. Synthetic billing and Telegram
sessions leave real delivery and provider acceptance open.

<a id="topic-4"></a>

## CI wheel for the tested source tree

The packaging job depends on Python quality. It checks the reviewed SHA
and tested tree, installs the wheel into a locked runtime, compares the
installed seed to the source file and validates both artifact checksums.
A local workflow rehearsal passed with an isolated clone and no remote
publication. The CI artifact belongs to its own hosted run.

<a id="topic-5"></a>

## Atomic verification of a staged candidate

Activation verifies the full logical candidate again inside the transaction
that records approval. The regression inserts an independent content change
after read-only replay. The edit remains visible and the candidate stays
offline even though the saved import summary and export digest still match.

<a id="topic-6"></a>

## Direct messages across a test-profile restart

The current recipient policy now gates administrative sends before enqueue
and again before each attempt. A restored job cannot reach a removed test
recipient. Public service retains numeric recipients without customer records.
All 43 targeted form and dispatcher tests passed with a synthetic transport.

<a id="topic-7"></a>

## Guarded and legacy native runtime profiles

All 38 isolated HTTPS cases passed against a local build of panel `01a9813`
with frontend `0682648` and bot application `a2bcd70`. Both explicit profiles
exercise purchased cards alongside expired trials, native links, counters,
external rows and trial cleanup restrictions. Telegram and payment events are
synthetic. The installed wheel passed two initializations of each synthetic
predecessor at schemas 48 and 50 through schema 63. Live Telegram, merchant
and deployed panel checks remain separate.

The opt-in stand now checks transitions of the write revision after a
refund, trial expiry and group transfer. It checks the pause evidence
separately and requires a rejected quote on a disabled legacy target.
The guarded profile still requires successful application and replay.
This updates the test contract only. The original measurements above stand.

<a id="topic-8"></a>

## Native command evidence in migration 63

An immutable outcome now separates explicit rejection, acknowledgment and
uncertain dispatch from card readback. Unknown or missing proof blocks
automatic reversal. A full verified refund settles a rejected operation in
either event order. Staff history separates the response from observed access.
Targeted tests exercise simultaneous manual edits, held funds, rejected
conversion, correction and maintenance, lost replies and repeated attempts.
Existing migrations 1–62 stay byte-for-byte unchanged in their SQL.

<a id="topic-9"></a>

## Fresh payment evidence in reviewed exports

The legacy import adapter reconstructs the live source snapshot before applying
reviewed terms. Obsolete cancellations and contradictory proof now stop
extraction. The 38 focused source and migration cases passed, including a late
verification, a changed application and an unsupported refund. These synthetic
fixtures cannot establish compatibility with a deployed historical archive.

<a id="topic-10"></a>

## Offline upgrade through schema 62

The installed wheel from application revision `97311e8` passed dependency
validation and initialized each populated synthetic predecessor twice. Schema
48 from #96 retained an issued trial without inventing pruning authority.
Schema 50 from #97 retained funded and applied orders in separate databases.
Both paths passed the snapshot, integrity, foreign key and empty queue checks.
No deployed database or legacy archive participated.

<a id="topic-11"></a>

## Expiry dispositions in order history

The staff filters classify expired free changes as closed while retaining
the original authorization. Funded changes remain visible for refund handling.
Both expiry cases passed, including searches scoped by owner and order. The
read projection preserves every stored financial fact and schema checksum.

<a id="topic-12"></a>

## Catalog readiness

Both publication reads now require a compatible group with an enabled node.
Stored reviews retain their full membership check. The customer card suppresses
purchase controls when current readiness is unavailable. Focused publication,
customer-card and renewal checks cover empty groups, changed membership,
incompatible and disabled members and renewal of a hidden offer. Stand and
visual acceptance remain separate.

<a id="topic-13"></a>

## Historical payment units

Legacy import overrides now share currency and provider validation with direct
extraction. Duplicate reviews, changed discount splits and mismatched Stars
counts block export. The 36 synthetic source and migration cases passed.
Real source-copy comparison and approval remain pending.

<a id="topic-14"></a>

## Conditional source approval

Native feed approval now covers stored and imported subscriptions during
conditional application. The worker preserves manual rows and removes revoked
marked subscriptions. Focused controller, projection, check, native adapter
and reconciliation tests passed with synthetic inputs. Live acceptance of the
optional API remains pending.

<a id="topic-15"></a>

## 2026-12-16: assembled reminder delivery candidate

The shared template candidate now includes confirmed manual passes, scheduled
observations, receipt-backed generation admission, histories/statistics and
owner-bound subscription controls. Bot migration 44 appends only the implemented
decision/run responsibilities; applied 1–43 and native clients/schema are unchanged.
No panel registry, writer, API or enforcement behavior is introduced.

The shared delivery runner returns unused attempts after failed/cancelled or
revoked preflight and rechecks lease ownership before API entry. Notice generations
can replace only proven-unsent work, carrying forward known rate-limit budgets
and deadlines. Confirmed, uncertain and partial receipts are never reopened.
Support and reminders share confirmed-message control binding. Current native
facts and the dedicated actor policy guard both manual and automatic sending.

Focused checks passed for preflight release/fencing, existing support controls,
concurrent passes, native/source changes, unknown/partial results, rate limits,
run leases, manual confirmation, owned callbacks, history, stats and preserving
prior data. Full assembled-head Actions/Sonar and combined actual acceptance are
still required. The stand remains the accepted schema-43 release; no deployment
or whole-function completion is asserted. Commercial CTA and F32 import remain.

<a id="topic-16"></a>

## 2026-12-16: shared reminder text editor candidate

All eleven type/stage notices are registered with the existing SQL editor and
kept in a feature-owned chooser instead of duplicating global directory buttons.
Input validation and result preview share the real notice renderer, declared
variables and native entities. Contextual help, staged publication, expected
revisions, saved receipts and exact return reuse existing components. Unavailable
preview facts preserve valid input and original SQL copy. Existing empty/deleted
data is retained; new notice input requires text, with disabling left to policy.

Focused reminder/old-editor/trial/settings dispatcher cases passed in batches,
including all eleven slots, confirmation after restart, replay, cancel, invalid
input, preview error/recovery, actor rejection and unchanged seeding semantics.
No panel operation or schema migration is added. Latest-head Actions/Sonar and
actual dedicated-bot acceptance remain required; F28 remains Connected.

<a id="topic-17"></a>

## 2026-12-16: confirmed reminder schedule acceptance

PR #90 `c30e1f0` passed the full existing Actions workflow, both required checks
and strict Sonar with zero unresolved findings and an OK gate. The isolated
42-to-43 upgrade preserved all 70 prior bot tables/data, checksums and SQL
content; previous profile and native clients/full schema/service were unchanged.
Applied migrations 1–43 are now immutable.

Actual Telegram exercised day/hour input, invalid order, contextual cancellation,
preview retained through a real restart and confirmation afterward, both type
switches, an individual stage switch, repeated refresh and exact source return.
The current native-read queue followed the paid switch. All policy values were
restored; the finished rehearsal has no input, grants or reminder jobs. Computer
control was released before restart and immediately after visual checks. This
accepts schedule editing, not complete F28; fixed function counts do not advance.

<a id="topic-18"></a>

## 2026-12-16: confirmed reminder schedule candidate

The existing administrative overview now opens type switches and four stable
stage cards with confirmed interval/switch edits. The editor reuses shared input,
form sessions and SQL copy; trial settings and reminders now share confirmed
save/edit/cancel navigation. A policy update, immutable saved decision and input
completion use one bot transaction with expected-revision and prior-policy checks.
No native rights, grants, expiry, money or delivery history is changed.

Bot migration 43 appends form state without modifying applied 1–42. Focused
application checks cover confirmation, explicit units/order, cancellation,
restart/replay, concurrent administrators, role/input rejection, transaction
rollback, source return and preservation. Full latest-head Actions/Sonar and
actual dedicated-bot acceptance remain required. Fixed function states do not
advance; complete F28 still needs templates, sender, histories and statistics.

<a id="topic-19"></a>

## 2026-12-16: administrative reminder read acceptance

PR #89 revision `f97a2bb` passed full Actions, both required checks and strict
Sonar with zero findings and an OK gate. The isolated bot-schema-41-to-42 upgrade
preserved all 69 prior tables/data, checksums and SQL content; previous profiles,
native clients, full schema and panel service remained unchanged. No sender or
new grant was involved. Applied migrations 1–42 are now immutable.

Actual Telegram exercised overview/type queues, repeat refresh, retained queue
refresh after restart, explicit native-read error without false zero, automatic
exact-config restoration, recovery and same-message text/admin return. The private
rehearsal finished with original roles/configuration and zero reminder jobs. This
accepts the read-only component, not complete F28. Its policy editor, templates,
sender, history/statistics and complete live lifecycle remain outstanding.

<a id="topic-20"></a>

## 2026-12-16: administrative current-reminder queues

The checked recipient component at `6bc6654` passed full Actions, both required
checks and strict Sonar with zero findings and an OK gate. An isolated checked-
wheel process then exercised actual native GET observations, stable repeated
queues and disabled-type exclusion with SQLite opened read-only. Native clients,
full schema/service, previous profiles and running bot PID/code were preserved.
No reminder sender or new grant was involved; this is read-component evidence.

The follow-on candidate connects a reminder entry inside the existing text
directory. Overview/type queues, eight-row pages, long names, native TGID links,
refresh and exact return reuse shared navigation/publication. Failed/changed
observations remain unavailable. Migration 42 appends one shared bot policy row;
applied 1–41, earlier content and panel schema are preserved. Missing/invalid
policy is not silently replaced. Focused UI/upgrade/shared-editor scenarios passed
with only failed/direct cases rerun after fixture corrections. Latest-head full
Actions/Sonar and real Telegram acceptance remain required. F28 is Connected;
the editor, templates, sender, histories/statistics and full lifecycle remain open.

<a id="topic-21"></a>

## 2026-12-16: current reminder-recipient calculation

An independent candidate begins F28 with a current read-only queue. Paid and
genuine new-trial recipients share one validated native observation; old TEST
records and unknown commercial markers are excluded. Disabled/unlimited paid
rights retain the agreed trial suppression rule. Four stable editable stage
identities and fixed expiry select only the nearest applicable stage. No missed
stage catch-up or implicit interval reordering occurs. Existing shared delivery
receipts suppress confirmed, uncertain or claimed work without another mutable
sent flag. Source expiry is not persisted as an access registry.

Native observation validation is shared with the existing paid/trial reads.
The existing trial reader exposes its latest issued grants for both Active and
reminder observations. Focused new and directly affected native/trial scenarios
passed 122 cases. No migration, runtime delivery, panel write or production
change occurred. Full latest-head CI/Sonar remain required. Settings/templates,
Telegram screens and shared send admission are the next scenario; F28 is Code
implemented, not Connected or Verified on the stand.

<a id="topic-22"></a>

## 2026-12-16: administrator trial settings acceptance completed

Actual Telegram covered the remaining retention/cooldown zero-value edits,
explicit confirmation and restoration of their original values. A real restart
and actual refresh retained the restored policy; navigation returned through the
same sales source to the administrator menu. The private settings rehearsal is
finished. Original description and roles, the previous bot profile, native clients,
full schema and panel service were preserved; no grant was issued.

The preceding documentation heads `54df60e` and `4be7cfc` passed both required
checks and strict Sonar with zero unresolved findings and an OK gate. No local
full-suite rerun or deployment was needed. This completes the administrative
settings component, not F19's lifecycle: positive native group/issuance conformance,
protected cleanup, paid conversion and basis propagation remain outstanding.

<a id="topic-23"></a>

## 2026-12-16: customer restriction stand acceptance completed

The checked runtime `5daca72` includes this restriction component. Actual
ordinary-participant acceptance completed the earlier administrator/profile
rehearsal: blocked message and callback, restriction surviving a real restart,
denied old administrator callback after unblocking, native owned-card read and
original administrator-role/menu restoration. Both fixture targets ended
unblocked. Native clients/full schema/service and the previous bot profile
were preserved. Temporary role changes were explicit fixtures; payment ingress
is covered by composed forwarding tests, not a real financial transaction.
F24 advances to Verified on the stand. The fixed candidate register is now
12 Verified, 5 Connected, 5 Code implemented and 10 Not started. No production
or panel change occurred; complete replacement remains unfinished.

<a id="topic-24"></a>

## 2026-12-16: confirmed administrator trial settings candidate

Actual Telegram acceptance then covered invalid duration input, cancellation,
confirmation after a real restart, both switch round trips, native bold SQL
description save/restart/refresh, original-value restoration and exact source
return. Native clients/full schema/service and the earlier bot profile stayed
unchanged. An unavailable inherited preview/refresh created no access. This
does not establish positive native group/issuance conformance or complete F19.

Revision `5daca72` subsequently passed 2,774 full Linux CI cases at 95% coverage,
both required checks and strict Sonar with zero unresolved findings/gate OK.
Its isolated schema-40-to-41 deployment preserved 68 prior tables/data, checksums,
existing SQL copy, previous profiles and native clients/full schema/service.
No new native grant was issued. Deployment and the actual settings evidence above
do not establish complete F19 acceptance.

Sales now reaches the trial policy editor. Shared forms stage one confirmed
change, reject stale concurrent decisions and retain an immutable save receipt
across restart/replay. The global switch remains the existing menu policy;
description editing uses the single SQL slot and native-entity editor. Existing
native client/grant parameters are preserved. Bot migration 41 appends forms
without changing applied migrations 1–40 or the panel schema.

The administrator's inherited-condition preview is read-only and uses existing
native group reads and shared presentation. Customer and administrator previews
paginate long descriptions without issuing access while browsing. Focused
form/UI/upgrade, role, repeat, source-return, native failure/recovery and
duration/preservation checks passed. Full latest-head CI/Sonar and actual
dedicated-bot acceptance remain required. No deployment, panel or production
change occurred. F19 remains Connected; retention cleanup, paid conversion and
immediate basis updates remain separate lifecycle work.

<a id="topic-25"></a>

## 2026-12-16: partial restriction stand acceptance and copy corrections

PR #86 revision `35bd8f3` passed 2,744 Linux Actions cases at 95% coverage,
both required checks and strict Sonar with zero unresolved findings/gate OK.
Only the dedicated test bot was deployed, upgrading an isolated bot profile
from schema 38 to 40 without changing its 65 earlier tables/data or previous
profiles. Panel clients, full schema and running panel service were preserved.

Actual Telegram covered cancellation, persisted confirmation after restart,
block/unblock and exact directory return. The ordinary-participant phase was
interrupted before acceptance; original roles and unrestricted access were
restored. F24 remains Connected. Two contradictory development-copy defaults
are corrected without startup overwrite. The isolated development profile's
exact untouched values were explicitly configured through revisioned content
updates; edited, empty, deleted and earlier-profile values were preserved.

<a id="topic-26"></a>

## Customer bot-restriction candidate

The existing administrative profile now stages a reason, previews and confirms
block/unblock, restoring the same source context. Its action shares the input
coordinator and saved-form lifecycle. Bot migration 40 appends immutable events
and administrative forms without changing applied migrations, panel schema or
client values. Revision/command checks prevent stale overwrite or replay after
a later unblock. Administrator protection is checked again at confirmation.

The private-action guard preserves successful-payment ingress and leaves all
provider callbacks, money/application workers, native access and outgoing
audiences unchanged. Focused composed UI/domain/upgrade/ingress checks passed;
latest-head full Actions/Sonar and actual dedicated-bot acceptance remain
required. See [the boundary](customer-restrictions.md). F24 is Connected,
not Verified on the stand. Production and panel were not changed.

Dedicated test participants now have an explicit optional allowlist distinct
from administrators. Its empty default preserves the previous intake boundary.
Public routes share the allowed-actor predicate; administrative views, callbacks
and menu visibility retain their true role predicate. Local checks exercise
ordinary support and owned native reads, private-note filtering, forged admin
callbacks and block/unblock across restart. The designated test-bot identity
guard remains unchanged; actual role-safe Telegram acceptance is still required.

<a id="topic-27"></a>

## New trial completion and repeat candidate

Bot migration 39 appends stable grant ordering and durable first completion
observations without editing applied migration 38. A bounded worker observes
only issued new grants; old trials and uncertain creates are not adopted.
Expiry, observed absence and recognized paid conversion remain distinct facts.
Unknown external deletion uses its observation time, never an assumed expiry.

Current repeat/cooldown policy and absence of any native TGID gate a new grant.
Reservation/final claim share the existing atomic attempt path; parallel repeat
requests create one access. A withdrawn repeat policy stops an unstarted claim.
Focused history, migration, shared UI and restart/concurrency checks passed.
Full latest-head Actions/Sonar remain required. The actual stand still runs
`beb6593`/schema 38. No panel or production changes or complete F19 acceptance
are claimed. See [the boundary](new-trials.md#completion-and-repeat-eligibility).

<a id="topic-28"></a>

## New trial first-issuance candidate

The candidate connects read-only preview, explicit first issuance, durable
bot attempts, one native Save, read-only recovery, shared subscription cards
and actual new-trial observations for the directory. It adds bot migration 38
and no panel changes. The complete trial lifecycle and actual dedicated-bot
acceptance are outstanding; see [the boundary](new-trials.md).

Code `beb6593` passed 2,680 full Linux CI cases, 95% coverage, both required
checks and Sonar zero unresolved findings/gate OK. A fresh dedicated-bot profile
clone applied migration 38 while preserving prior data and the earlier profile.
Actual Active/profile-return and unavailable-trial reads passed without a new
grant or panel-client/schema changes. Positive issuance awaits installed group
conformance; F19 and F22 remain Connected. Migration 38 is now immutable.

<a id="topic-29"></a>

## Administrative user directory candidate

The candidate uses one existing customer registry, native commercial marker
validation and shared profile rendering. All/exact-search/pages/contextual return
are connected. Nine selection, 28 native/access read and 35 composed/navigation/
shared-profile cases passed. It adds no panel API, schema or client registration,
and no bot migration. A missing new-trial source remains explicit unavailability
for Active; it is not represented as an empty trial population or partial
paid-only total. Code revision `93668c9` passed 2,623 Linux CI cases at 95%
coverage and both required checks with Sonar zero unresolved findings/gate OK.
Actual dedicated-bot acceptance exercised All pages, exact and ambiguous search,
username changes, precise profile return and restart; native client values and
schema remained unchanged. See [the boundary](user-directory-plan.md#dedicated-bot-acceptance).
F22 remains Connected: its new-trial source and complete Active acceptance are
still required. The function count does not advance from this partial evidence.

<a id="topic-30"></a>

## Direct administrative message candidate

The candidate's `bed0951` code passed 2,580 full Linux CI cases at 95% coverage,
both required checks and Sonar with an OK gate and zero unresolved findings.
Actual dedicated-bot acceptance then verified recipient search/choice,
formatted preview/edit, cancellation, restart, delivery, terminal rejection and
no duplicate on refresh. F26 is now Verified on the stand within that boundary;
see [the complete evidence](direct-messages.md#dedicated-bot-acceptance).
The earlier implementation checkpoint below is retained as historical evidence.

F26 is connected on an independent branch while PR #82 awaits installed-panel
HAPP conformance. Recipient search reuses the known-customer registry, supports
an unknown numeric TGID, requires explicit choice for ambiguous stored usernames
and fixes the selected numeric identity. One confirmed text request and its
saved form receipt commit atomically in the bot database. Delivery reuses the
shared runner, including terminal rejection, known retry timing and explicit
unknown outcomes. No panel API, schema, client or behavior changes are involved.

Twenty-two core cases passed. Seventeen composed UI cases and the direct
schema-36 upgrade case passed after the administrative input entry was wired
through the existing input coordinator. The full latest-head CI/Sonar and
actual dedicated-bot rehearsal are still required. Component evidence does not
advance F26 to Verified on the stand.

F13 now has actual native-marker/card/restart/failure and cyclic-reset display
evidence. F14's actual UI/copy rehearsal passed, but the installed native HAPP
endpoint returns 400; PR #82 remains open. Its panel must be updated by its owner,
not by this bot work. See the current acceptance register for the fixed totals.

<a id="topic-31"></a>

## Native subscription card stand acceptance and link candidate

PR #81 head `278829f` passed 2,540 Linux CI cases at 95% coverage, both required
checks, an OK Sonar gate and zero unresolved findings; merge `035daeb`. The exact
head was deployed only to the dedicated test bot, applying bot migrations 33–36
while preserving previous migration checksums, tables and content edits.

Actual native API and Telegram Desktop acceptance confirmed seven matching
cards, including manual markers, and five excluded records. In-place arrows,
expiry/enable/delayed states, finite/unlimited traffic, long Unicode text pages,
refresh after restart, owner-change denial/restoration, API failure/recovery and
close revocation passed. The native schema and client values were unchanged by
reads; panel code/process were unchanged. Payments remained disabled. This does
not claim an unchanged legacy database startup or complete migration.

The following candidate connects panel-published HAPP/Clash URLs and independent
native reveal/copy controls to the same reader and card. It also exposes native
reset interval/date only for finite cyclic quotas. No panel endpoint, schema,
client write or payment operation is added. Candidate stand acceptance remains
pending; see [the URL boundary](subscription-links.md).

<a id="topic-32"></a>

## Commercial marker recognition bootstrap

Added a bot-only, explicit maintenance import for the previous catalog's stable
keys, labels and exact PLAN aliases. It supplies the existing subscription
browser without panel enrollment or a client registry. The full batch is atomic;
conflicting names or alias owners fail without replacing destination settings.
Retries retain existing terms, revisions and visibility; new offers remain
drafts without periods. Old trial entries are rejected. This is a label import,
not completed financial migration, native paid application or stand acceptance.
See [the source contract and limits](commercial-marker-import.md).

Latest user clarification, 2026-12-15: matching TGID/commercial desc markers
admit manually created panel clients as normal managed access. No historical
origin/payment gate or provenance registry is required. Old trial accesses and
old trial eligibility history are not imported into the new trial system;
existing panel records are left for the administrator's expiry cleanup. This
supersedes the origin-proof investigation recorded below.

Current-state override, 2026-12-15: the panel-storage integration proposal in
PRs #41–#45 and dependent bot PR #76 is stopped. Earlier passing checks and
completion statements below are historical component evidence, not acceptance
of that architecture. The former weighted progress figure is withdrawn; see
[the reassessment](panel-api-reassessment.md) and [status](status.md).

This is the preserved revision-specific record through PR #66's local checks.
Statements such as "pending" describe their original checkpoint, not today's
status. Later evidence in this ledger may supersede them. Use
[status.md](status.md) for the current acceptance totals, deployed revision,
dependencies and remaining scope. The historical entries below are retained
without deleting earlier evidence.

Updated: 2026-12-14. Goal remains active. No sub-agents are used.

Progress is measured against these weighted deliverables. Partial credit is
reported only with the completed evidence below; it does not mean a feature is
ready for production.

| Deliverable | Weight | State |
| --- | ---: | --- |
| Architecture and scope with migration constraints | 10% | Merged in PR #1 |
| Versioned panel contract and gap register | 10% | 9 points: reviewed proposal, read adapter, gap register and coordinated schemas; final live conformance point pending panel implementation |
| Modular foundation, SQL content and validated configuration | 10% | Merged and verified |
| CI, coverage and successful Sonar quality gate | 10% | CI and Sonar successful; required on main |
| Live Telegram prototype and recorded acceptance | 15% | API/Desktop/restart verified in PR #2; mobile and display variants pending |
| Customer/catalog/subscription scenarios | 10% | 3 points: customer identity, draft metadata and independent period editing verified; publication, subscription and customer sales flows pending |
| Payment, entitlement and referral scenarios | 15% | Blocked by panel contract implementation |
| Support, content and administrative scenarios | 10% | 9 points: SQL FAQ management, core support, notices, input cleanup, welcome editing, information/link management and confirmed menu administration with durable refresh verified; remaining administration and broader acceptance pending |
| Migration rehearsal and complete test-host acceptance | 10% | Not started |

Verified discovery: the bot repository starts at `fc1bed6`, the panel reference
at `5aceb16`. The test host is reachable over SSH/22 and runs Python 3.14.4.
The dedicated test-bot identity was verified against private settings.
Its token was not printed or copied into the repository. The private test panel service was unchanged.

The test bot may have been used for earlier experiments. Check webhook and
polling ownership before deploying; never discard pending updates implicitly.

<a id="topic-33"></a>

## Current checkpoint

Information/link management has passed its domain, composed adapter, CI/Sonar and
dedicated Telegram Desktop acceptance. It adds one support/content/admin point,
bringing overall verified progress to 63%. That acceptance used `b092c2a`.
Confirmed menu administration and durable refresh now add one administrative
point, bringing verified progress to 64%. The dedicated test runtime is `558a242`.
PR #51 final documentation head `2db0cbf` passed both required checks and an OK
Sonar quality gate with zero unresolved issues; it merged at `ce81c24`.
Other administration, commercial scenarios and migration remain pending.

The next menu-policy domain passed 113 focused policy/direct-upgrade/information/
customer/concurrent-startup cases locally. It keeps eight root entries and two
new-action controls independent, preserves contextual access for entry-only
features and reuses the existing information switch. Its direct schema-23 upgrade
retains a pending link confirmation. Runtime guards, the unified administrative
card and deduplicated keyboard refresh remain required adapter work; no additional
acceptance point is assigned to this domain alone.

Policy PR #52 final head `925f292` passed 1,332 CI tests at 94% coverage, both
required checks and an OK Sonar quality gate with zero unresolved issues. It
merged at `1624acb`. The separate keyboard/admin/root-entry adapter passed an
initial 78-case combined set and a subsequent 49-case runtime/FAQ-input/support
regression set. It still requires its own CI/Sonar and live acceptance; event/
periodic deduplicated keyboard refresh and actual order-boundary enforcement
remain separate work.

Menu adapter PR #53 final head `bb4a982` passed all 1,369 Linux CI cases at 94%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. It merged at `73d5369`. The exact runtime was deployed to the dedicated
test bot, upgrading schema 23 to 24 while retaining previous copy and business
data. Actual Desktop actions verified confirmation through a real restart,
save/return, keyboard preview, rejection of an obsolete disabled label and return
to the administrative home. Original flags were restored. The panel process and
binary were unchanged. Applied migrations 1–24 are now immutable.

The next menu-delivery boundary stores one latest keyboard intent per existing
customer and reuses the shared delivery ledger. Its focused cases cover parallel
scans, restart, source-update replay, change/reversion, terminal uncertainty,
rate-limit retry, access withdrawal and schema-24 upgrade. Event/periodic runtime
integration and live refresh acceptance remain required; no new goal point is
assigned to this storage boundary alone.

Receipt PR #54 final head `8b4a4a8` passed all 1,402 Linux CI tests at 94%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. It merged at `05ece3e`. Its runtime adapter passed an initial 88-case
composed menu/administrator/prototype/native-content set. After adding the
busy-request explanation, all 163 expanded receipt, welcome, information/link,
FAQ-input and support-closure regression cases passed.

Menu-refresh runtime `558a242` passed all 1,420 Linux CI cases at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
Its direct schema-24 upgrade preserved previous data. Actual Desktop and SQL
receipts verified periodic deduplication, one explicit `/menu` response,
confirmation-triggered keyboard change, a real restart without repeat delivery,
and restoration. An actual welcome input deferred a controlled policy change
across worker cycles; cancellation delivered it once without changing the
published welcome. Original policy and input state were restored, and Back
returned to the original administrative home. The panel process and binary were
unchanged. Applied migrations 1–25 are now immutable. Final documentation head
`cd9d304` passed its own 1,420 Linux CI cases at 94% coverage, both required checks
and an OK Sonar quality gate with zero unresolved issues. PR #55 merged at
`8e17822`; the remaining goal scope is unchanged.

The next local catalog publication boundary shares the existing offer decoder
and selected-group validator. A confirmed hidden/published target retains terms
and mappings, verifies current group facts for publication and checks local
source/revision again inside the write transaction. It performs no panel mutation
and has no Telegram exposure yet. Its initial publication/binding/draft/query
set passed 99 cases; the full catalog regression set passed all 218 cases. Ruff
and strict mypy pass across 302 source files. PR #56 final head `c92fd7a` passed
all 1,446 Linux CI cases at 94% coverage, both required checks and an OK Sonar
quality gate with zero unresolved issues. It merged at `0d58d5d`. Full catalog/
order integration remains required; verified progress stays at 64%.

The next order ledger stores immutable versioned purchased values and reserves
one customer-wide active slot across purchase/renewal/change in the same SQL
transaction. Identical source replay returns the original order, while changed
terms conflict. Current new-action flags do not invalidate existing orders.
All 130 focused order/customer/WAL/policy/publication cases passed. PR #57
final head `6f832cb` passed all 1,479 Linux CI cases at 94% coverage, both required
checks and an OK Sonar quality gate with zero unresolved issues. It merged at
`c920d49`. Ruff and strict mypy passed across 308 source files. Migration 26 is
undeployed; checkout
admission, payment lifecycle, hold release and entitlement application remain
unfinished. This storage boundary has no Telegram exposure and adds no goal
point before the complete commercial scenario is accepted.

The next pure change-price module selects nearest source/target periods
independently, compares exact daily rates and prorates the exact remaining time.
It retains whole-ruble HALF_UP and the one-ruble positive minimum, while a
downgrade is distinct from a free change. All 52 focused pricing/order cases
passed. A private 1,200-case synthetic comparison matched the legacy pure price
selection/direction/charge without importing legacy code into the repository.
PR #58 final head `23ea7cf` passed all 1,498 Linux CI cases at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `2d7826b`. Qualified checkout/application integration remains required.

The next purchase admission flow resolves the real actor/customer/source,
requires a published enabled offer/period and current group facts, discovers only
owner-scoped retained trials and requires an advertised provision/conversion
command. Current charge/discount is a required port, not an implicit default.
Reviewed values are revalidated before the same-transaction immutable reservation.
The first composed checkout/order set passed 56 cases, followed by a 164-case
checkout/order/catalog/panel-client/pricing regression set. The final expanded
checkout/order set passed all 61 cases, including cancelled reads, a disabled
period and a trial converted elsewhere, plus identical/independent parallel
proposals. It has no Telegram/provider exposure or live
panel conformance yet. Own CI/Sonar and complete commercial acceptance remain
required; verified progress stays at 64%.

Purchase admission final head `f304b7c` passed all 1,526 Linux CI cases at 94%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. PR #59 merged at `d9c8523`. Complete commercial acceptance remains pending.

The next Platega read/verification boundary passed all 150 local provider and
existing panel-adapter cases, with 100% statement/branch coverage of the new
provider boundary and shared bounded response reader. Purchased amount, customer
fee and narrow established rounding remain distinct; ambiguous responses cannot
authorize another invoice. Ruff and strict mypy pass across 322 source files.
No live provider call, invoice creation or entitlement application is claimed.
Its own CI/Sonar and complete payment lifecycle remain required; progress is 64%.

Platega final head `8eec164` passed all 1,639 Linux CI cases at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
PR #60 merged at `c509dc2`. Its rebased checkout/provider/panel/order set passed
all 211 local cases. No deployment or live provider acceptance is claimed.

The next durable payment-evidence ledger passed an initial 181-case local native
SQL/order/provider set and a final 70-case SQL/order set including two corruption
cases. It preserves one immutable provider reference and one verified money
record per order, without releasing its hold or applying access. Migration 27
is undeployed. Own CI/Sonar, creation/reconciliation lifecycle and complete
commercial acceptance remain required; verified progress stays at 64%.

After rebasing onto the current provider/purchase base, the combined evidence,
order, checkout, WAL and cancellation set passed all 106 cases. The separate
customer/predecessor-schema set passed all 24 cases. Concurrent-startup checks
explicitly expect versions 1–27. No applied migration was rewritten.

Payment-evidence PR #61 final head `28be8df` passed all 1,676 Linux CI cases at
95% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `206f94f`. Runtime and deployment remain unchanged.

The next method-free Platega request/response contract passed all 255 local
creation, verification, transport, panel and payment-evidence cases. It preserves
exact minor-unit money and stable customer metadata, shares strict JSON/HTTPS
validation and rejects oversized normalized URLs without serializer warnings.
It sends no POST and adds no migration. Own CI/Sonar and durable issuance remain
required; verified overall progress stays at 64%.

Invoice-contract PR #62 final head `4a8b86d` passed all 1,746 Linux CI cases at
95% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `b671d07`.

The issuance branch first prepared the genuine schema-26 upgrade fixture through
a shared order test factory; all 34 order/upgrade cases passed. Its durable
creation boundary then passed an initial 115-case intent/evidence/order set and
an expanded 179-case intent/evidence/order/checkout/WAL/cancellation/customer set.
Issuance coverage was 98.31%. All 49 issuance cases passed after splitting native
SQL and provider orchestration into separate suites with shared fixtures.
Migration 28 is undeployed. Own CI/Sonar, verified unknown-outcome recovery,
actual provider POST, checkout UI and complete commercial acceptance remain
required; verified overall progress stays at 64%.

Final issuance PR #63 head `57dede1` passed all 1,795 Linux CI cases at 95%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. It merged at `df5ef6c`.

The next HTTP creator adapter passed a composed 421-case contract, verification,
transport, native issuance, evidence, order, checkout, customer/startup and
migration set. Provider/issuance coverage was 99.35%. It sends frozen bytes only
through the durable claim boundary and retains valid invoice identity when
advisory expiry is unavailable. Migration 29 preserves previous phases and money
and rolls back an interrupted table replacement. All migrations 1–28 remain
unchanged. No real provider request, runtime exposure or deployment occurred.
Own CI/Sonar and complete commercial acceptance remain required; progress is 64%.

Final transport PR #64 head `5d54eb8` passed all 1,856 Linux CI cases at 95%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. It merged at `8681eaf`. No runtime or panel deployment occurred.

The next recovery component compares an existing provider transaction with the
owner-bound frozen create request. It distinguishes correlated observations from
confirmed money, preserves original references and checkout results, and commits
the reference, immutable observation and verified money atomically. It performs
no second POST, hold release or panel operation. Migration 30 is undeployed;
all migrations 1–29 remain unchanged. The initial focused recovery/verification/
evidence/issuance/upgrade set passed 191 local cases. The expanded recovery,
interruption, real-HTTP-adapter, forward-upgrade, customer and startup set passed
all 154 cases, with 97% recovery/verification statement/branch coverage; shared
verification had 100% coverage in that run. Ruff and strict mypy across 342 source
files pass. Own CI/Sonar and complete runtime commercial acceptance remain
required; progress stays at 64%.

Recovery PR #65 final head `15793ad` passed all 1,908 Linux CI cases at 95%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. It merged at `2869bbf`. No runtime or panel deployment occurred.

The next owner-scoped financial read model combines the checked order, original
creation result, immutable reference, last recovery observation, verified money
and hold in one SQL snapshot. It performs no HTTP or mutation, invents no checkout
URL and does not infer access application from money or hold absence. All 122
composed read/order/recovery/evidence cases passed locally, with 100% statement/
branch coverage of the new read component. Ruff and strict mypy across 346 source
files pass. It adds no migration or runtime entry. Own CI/Sonar and complete
commercial acceptance remain required; verified progress remains 64%.

Panel implementation PR #42 is ready for panel-owner review at `842fd2e`.
All nine checks passed, including native SQLite/backup and race checks; Sonar
reported an OK quality gate and zero unresolved findings. One unrelated existing
node-agent random-port collision passed on its specific job retry. Neither panel
PR #41 nor #42 has been merged or deployed. Bot documentation PR #47 merged at
`e86e5ce` after its own 1,163-test CI and successful Sonar checks.

The information domain passed 89 focused information, direct-upgrade, FAQ and
text-editor upgrade cases locally. Ruff and strict mypy pass.

The domain PR #48 final head `a610e3f` passed all 1,204 CI tests at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `d58cd1d`. The separate browser, feedback and visibility adapter
passed its initial 48 local cases and expanded 40-case set.

The next link-form domain passed 105 focused native SQLite, direct-upgrade,
information, customer and concurrent-startup cases locally. Migration 23 adds
staged commands and atomic saved receipts.

Browser PR #49 final head `b4e1e55` passed all 1,238 Linux CI tests at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `9d2416f`. No runtime or panel deployment occurred.

The link-form domain baseline `4670749` passed all 1,273 local tests at 94.43%
statement/branch coverage. A subsequent native URL-size regression was first
reproduced and then corrected with 17 focused validation/staging cases. The final
domain head subsequently passed its own CI/Sonar checks before merging.

Link-form PR #50 final head `08be3d0` passed all 1,275 CI tests at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `25d4f80`. The URL-button
adapter additionally passed 45 composed link, information and existing FAQ cases,
including maximum native URL/label sizes, lost-publication replay and preservation
of a newer FAQ input. Final runtime `b092c2a` passed all 1,290 Linux CI tests at
94% coverage, both required checks and an OK Sonar gate with zero unresolved issues.
It was deployed only to the designated test bot after a verified online schema-21
snapshot. The direct 21-to-23 upgrade retained all prior content and catalog,
support, FAQ and customer identity facts. Migrations 1–23 are now immutable.

Actual Desktop actions created one link, retained its URL-input step through a
real restart and retained the saved result through a second restart. Visibility
changed only after confirmation. The public menu showed the section, its native
formatted description and document button. Feedback with absent contacts used the
explicit empty state. After exact fixture cleanup, refreshing the old feedback
card removed its previous controls; `/menu` omitted the restored hidden section.
An information card initially reused welcome-specific guidance. The correction
uses a new SQL key, preserves existing copy and was separately checked on the
deployed `b092c2a` card. See information.md for evidence and remaining limits.

Overall verified progress: 64%; prototype, SQL FAQ management, core support with
notices and cleanup, customer identity, draft metadata and independent period
editing, confirmed welcome editing, information/link management and confirmed
menu administration with durable refresh are recorded.
Thirteen of the prototype's fifteen percentage points have evidence. Mobile
and larger-text checks retain the remaining two points.
Nine of the ten support/content/admin points are verified: three for user FAQ
browsing, administrative creation/edit/publication and section management; one
for core support navigation/input/history; one for counterpart delivery and
runtime closure; one for original-input ownership, proof and cleanup; and one
for confirmed SQL welcome editing with bot-name substitution and distinct
`/start`/`/menu` behavior through real restarts; and one for SQL information,
explicit feedback, confirmed link management and current visibility checks; and
one for confirmed menu policy, current root-entry checks and deduplicated
event/periodic keyboard delivery through restart and active-form deferral.
Remaining administration, independent account/client acceptance and the other
product scenarios remain pending.
Three customer/catalog points are verified: one for stable customer identity,
one for hidden-draft metadata and one for independent draft-period editing.
This does not credit publication, purchases or technical subscription operations.
The contract currently contributes nine points; its final point is reserved for
live conformance against the implemented scoped panel API. Architecture,
foundation and CI contribute ten each. These credits total 64 of 100.

PR #1 merged at `69467a6`. Its head `2fe54f6` passed GitHub CI and SonarCloud
with zero unresolved findings. Main requires `Python quality` and
`SonarCloud Code Analysis`, including administrator merges, and disallows
force pushes. Architecture documents were reviewed against the agreed
functional source in `bot-sui-audit/stage3.1`. Those files
are advisory; runtime facts and the user's latest instructions take precedence.
Do not import the archived audit, secrets or legacy installer into this project.

Foundation evidence: ordered/checksummed migrations, transactional rollback,
SQL content with revision checks, seed preservation for empty/deleted values,
UTF-16 entity rendering, configuration validation and test-bot identity check.
Eighteen tests cover these behaviors; coverage is 100%. The prototype adds
fourteen behavior/runtime cases, bringing the local total to 32 at 100%
coverage. It uses synthetic data, checks the dedicated test bot identity and
refuses to start when an existing webhook is present.

PR #2 merged at `08d9cda`; its final head `7cf0905` passed CI and Sonar with
zero unresolved findings. Next: wire verified components into complete
customer/catalog and content scenarios. Native edited-content rendering is
merged; mobile/display acceptance remains explicit follow-up work.

<a id="topic-34"></a>

## Live prototype checkpoint

The exact PR #2 revision `410a5a7` passed CI and Sonar and was deployed to the
dedicated private test host with zero automatic restarts; the test panel
process and binary were unchanged.
Configuration, token and runtime SQL are held in protected private locations.
The private operational launcher `deploy_prototype.py` rejects any
other host or bot ID and verifies wheel/requirements checksums before installing.

Live `/start`, both period previews, subscription/help navigation, native copy
and explicit text view were exercised in Telegram Desktop 7.5.2. A SQL edit
survived a real service restart and reseeding. The test service remained active
with zero automatic restarts and no error-priority journal entries.
The real widget rejection changed the presentation decision: native Rich
Messages are now the primary cards and unsupported widget code was removed.
Full evidence and remaining client checks are in interface-prototype.md.

<a id="topic-35"></a>

## Panel read adapter checkpoint

The panel reference is still `5aceb16` after fetching main. The new read adapter
targets proposed v1 fixtures only. It validates contract/panel identity, checks
ownership, preserves unknown counters, redacts subscription URLs and exposes
bounded failures without implicit retries. It has no entitlement writes and
is not wired to the prototype or test panel. This work does not advance the
percentage until its PR checks are complete; live panel acceptance is pending.

PR #3 merged at `57b73f5`. Final head `7e5b06e` passed CI and Sonar with zero
unresolved findings. All 69 tests passed with 100% statement/branch coverage.
The adapter remains fixture-verified, without a corresponding live panel API.

<a id="topic-36"></a>

## Customer registry checkpoint

Migration 2 and the customer registry are on `feat/customer-identity`. They
preserve the existing content migration and avoid a parallel username registry.
Customer references are stable through concurrent first observations, later
renames and username removal. Unknown historical registration stays unknown.
Search/directory semantics are documented in customer-identity.md. Runtime
collection and actual user/admin screens are not wired yet; no live scenario
credit is assigned for this component alone. No production data was accessed.

PR #4 merged at `ddd857f`. Head `8f5e22a` passed CI and Sonar with zero open
findings. All 93 tests passed; statement/branch coverage was 99.44%.

<a id="topic-37"></a>

## Formatted-content delivery checkpoint

The `feat/formatted-content-delivery` branch replaces prototype-only text
conversion with a shared native-entity delivery path. It preserves SQL
formatting, safely splits long text and retains return actions. Welcome, help
and support now use it. Editors and article publication are still pending.
The branch must pass CI/Sonar and live test-bot verification before merge.

Runtime head `e139bf2` passed Linux CI and Sonar with zero open issues and was
deployed to the designated test host. Local tests: 116 passed, 99.51%
statement/branch coverage. The service had zero automatic restarts and no
error-priority journal entries. A real formatted SQL FAQ edit retained bold,
URL and Python code entities and its contextual return; Desktop rendering
was inspected. Original FAQ content was restored with revision checks. The
test panel was unchanged. Desktop also verified the contextual button opens
the original subscription. Acceptance is complete for this component; every
later revision still requires its own CI/Sonar result before merging.

PR #5 merged at `33f8164` after final head `69ff8f0` passed CI and Sonar with
zero open issues. Runtime remains the tested `e139bf2`; later changes were docs.

<a id="topic-38"></a>

## Next application work

Complete FAQ management and actual feature-route wiring, then introduce the
customer/catalog scenarios using the merged registry and shared navigation.
The versioned panel API is still absent at refreshed reference `5aceb16`;
its required implementation needs a separate panel PR before live entitlement
tests. Keep synthetic commerce separate until those use cases and the panel
operation API are accepted. Do not start a second polling process with the
same test token. Production remains frozen.

<a id="topic-39"></a>

## Concurrent initialization correction

The Linux CI run for the formatted-content branch reproduced a
journal-mode transition race in the existing concurrent v1 upgrade test.
`PRAGMA journal_mode=WAL` failed with SQLITE_BUSY before the migration
transaction. The isolated correction retries only BUSY/LOCKED during that
transition with a deadline, consumes/closes its result cursor, and verifies
that WAL was actually selected. It never retries arbitrary migration writes.
Real-lock tests cover release, deadline, read-only failure and cancellation,
plus ten concurrent initializers. PR #6 merged at `07a4b05` after final head
`86ff1d7` passed Linux CI and Sonar with zero open issues. The content branch
incorporates that correction; no test was removed or skipped.

<a id="topic-40"></a>

## Durable navigation checkpoint

`feat/durable-navigation` introduces migration 3 and a shared context store.
Callbacks are owner/chat/message-bound and restore origin/filter/page/search
after restart. Close affects only its display context. Draft and commercial
idempotency remain feature responsibilities. The implementation and acceptance
scope are in navigation.md. It is not yet wired into runtime; no user-scenario
percentage is awarded for this component alone. Existing migrations retain
their checksums, and the v1 upgrade tests now verify arrival at schema 3.

Local verification: 151 tests passed, including 35 navigation cases; overall
statement/branch coverage 99.60%. Ruff and strict mypy pass. An added regression
first reproduced acceptance of an earlier button after editing its message;
the current-message binding now rejects it without losing Back context.
PR #7 merged at `9c537c6` after final head `9f028e2` passed CI and Sonar
with zero open issues. Runtime adoption remains application work.

<a id="topic-41"></a>

## FAQ tree checkpoint

`feat/faq-tree` implements the SQL FAQ tree, shared text/entity serialization,
stable route assignments, ancestor visibility and transactional editing,
reordering, branch deletion and clear. Migration 4 leaves an empty FAQ on new
installs and preserves earlier schema checksums. No production data was read
or imported. The schema-3 upgrade retains existing content and navigation.

Local checks: 198 tests pass, including 47 FAQ cases; coverage is 99.09%.
Ruff and strict mypy pass. A 1,100-level tree is read/deleted successfully.
The user browser, administrator editor and live acceptance are pending.
Percentage remains 53% until a complete application flow is verified.

PR #8 merged at `8a86208` after final head `4c4594a` passed CI and Sonar with
zero open issues. Its tree/domain operations remain separate from polling UI.

<a id="topic-42"></a>

## FAQ browser checkpoint

`feat/faq-browser` wires the real SQL FAQ menu into the dedicated test runtime.
It adopts shared message publication and actor serialization, edits cards in
place and retains text, child-list and origin context. The external-origin
restorer is defined and behavior-tested; the real subscription feature and
administrator editor remain pending. Existing prototype help is explicitly
synthetic and is not used as a fallback by this browser.

Local suite: 221 tests passed, including 23 new browser/publication cases;
coverage was 99.03%. Further display refactoring reuses one pagination helper.
Ruff and strict mypy pass. Final CI/Sonar and live API/Desktop acceptance are
required before this browser PR merges. Production remains untouched.

Live head `b8056cd` passed CI and Sonar with zero open issues and was deployed
only on the test host. Desktop verified empty state, nested pages, pagination,
formatting, root return and Back after a real service restart. The same message
ID was retained through transitions. The real API deleted both test cards and
their old references no longer resolve. Fixture IDs/revision were checked before
cleanup; the FAQ is empty again. Full evidence and limitations are in
faq-browser.md. Final documentation still requires its own checks before merge.

PR #9 merged at `c998eec` after final head `63a108a` passed Linux CI and
Sonar with zero unresolved issues. The deployed runtime remains `b8056cd`;
subsequent changes in that PR were documentation only.

<a id="topic-43"></a>

## FAQ editing transaction checkpoint

`feat/faq-edit-drafts` adds migration 5 and durable editing input/preview state.
Publication and its saved receipt share the same transaction and existing
FAQ write functions. Saved confirmations replay without duplicate creation;
stale tree revisions never overwrite another administrator's content. No
Telegram editor or new deployment is included in this component.
Progress remains 54% until the full administrative scenario is verified.
Verification and lifecycle details are in faq-editing.md.

Local verification: 247 tests pass at 98.92% statement/branch coverage; Ruff
and strict mypy pass. Initial CI passed, but Sonar reported six maintainability
findings. They are addressed without exclusions: target snapshot validation is
separate, the transaction reserves its revision before yielding, and assertions
report individual failures. The receipt-failure regression still requires all
content and revision changes to roll back together. Final checks remain required.

PR #10 merged at `4add162` after final head `406d3af` passed both required
checks with zero unresolved Sonar findings. Its component remains covered by
the real SQLite receipt-failure and concurrent-publication regressions.

<a id="topic-44"></a>

## First administrative FAQ scenario

`feat/faq-admin-editor` wires administrator entry, management pagination,
section/link creation, formatted edits, preview, publication and cancellation.
Callbacks now share the reusable navigation dispatcher and actor lock.
Commands, menus and other navigation end the preceding input context.
The dedicated prototype composition is separately testable without polling.

The assembled aiogram application was exercised through a local Bot API
transport and real SQLite: formatting, nested sections/links, exact Back page,
restart, menu exit, conflict, role revocation, expired Close, stale callbacks
and long previews. The initial full suite passed 258 tests at 97.19% coverage;
the subsequent twelve focused integration cases pass. Ruff and strict mypy
pass. Exact-head Linux CI/Sonar and live test-bot acceptance remain required.
Progress stays at 54% until those checks complete. Visibility/order/delete/route
management and the other administrative features are still pending.

Live head `d9aa922` passed Linux CI and Sonar with zero unresolved issues and
was deployed only to the dedicated private test host. Desktop verified administrator entry,
section creation, native bold input, unpublished preview, a real service
restart, publication, user FAQ rendering and Back. SQL confirmed no published
entry before Save, then exactly one entry with the original bold entity.
The management card retained message ID 407; user browsing retained ID 411.

After checked fixture cleanup the FAQ is empty again and both rehearsal cards
were closed through the real Bot API. The service remains active with zero
automatic restarts; the bounded 15-minute journal check found zero error
markers. Deployment verified the panel process and binary were unchanged.
This completes one additional support/content/admin point: progress is 55%.
Final documentation still requires exact-head checks before PR #11 merges.

PR #11 merged at `4eaab47` after final head `30eb42c` passed both required
checks with zero unresolved Sonar findings. Runtime remains the accepted
`d9aa922`; subsequent changes in that PR were documentation only.

<a id="topic-45"></a>

## FAQ visibility, ordering and deletion

`feat/faq-management` adds section settings, explicit visibility, adjacent
ordering and distinct branch-delete/root-clear previews. All FAQ workflows
share administrative publication and return handling. The application tests
now reuse one isolated Telegram/SQLite harness. No migration or infrastructure
change is required. Acceptance details are in faq-management.md.
Progress remains 55% until exact-head checks and live rehearsal complete.

Local verification: 284 tests passed at 97.14% statement/branch coverage,
including twelve management integration cases and twelve metadata cases.
Ruff and strict mypy pass. The final callback state omits unused ordering
arguments; direction is fixed by the registered adjacent-move action.

Live head `7d0dcb1` passed both required checks with zero unresolved Sonar
findings and ran only on the designated test host. Desktop verified section
settings, hide/show, both move directions, the delete warning/cancel path and
the distinct clear preview. SQL confirmed child flags and exact list order.
After a real service restart, the guarded helper resolved the saved branch
confirmation through the shared application handler and verified its return;
clear then removed the remaining synthetic data. The rehearsal card was closed
through the real Bot API; FAQ is empty. Limitations are in faq-management.md.
This verifies the third support/content/admin point: overall progress is 56%.
The final documentation revision still requires its own checks before merge.

PR #12 merged at `01c9738` after final head `fab8828` passed both required
checks, an OK Sonar quality gate and zero unresolved findings. Runtime remains
the tested `7d0dcb1`; later changes in that PR were documentation only.

<a id="topic-46"></a>

## Telegram customer observation

`feat/telegram-customer-observation` wires actual message/callback identities
into the existing customer registry before handlers run. A shared private-actor
boundary replaces repeated checks in menu, FAQ, navigation and input flows.
The configured test-administrator intake policy remains separate from future
production commerce rules. Customer references remain stable across restart
and username changes. See customer-identity.md for timestamps and ownership.
Progress stays at 56% until complete customer application scenarios are
verified. User/admin profile, catalog and payment screens remain pending.

Local verification: 301 tests passed at 97.30% statement/branch coverage.
Seventeen new cases exercise actor boundaries and registry observation,
including actual assembled routing and concurrent/reordered identities.
Existing callback unit tests now use typed callback doubles so they exercise
the same boundary as real aiogram updates. Ruff and strict mypy pass.

Runtime head `056ca87` passed both required checks with zero unresolved Sonar
issues and was deployed only to the designated test bot/host. A real `/admin`
message created the previously absent customer. A callback after a real service
restart advanced interaction time without changing customer reference or first
observation. Guarded comparison confirmed current Telegram identity attributes;
no attribute or token was printed. The bot itself was not registered. Service
is active with zero automatic restarts and the test panel was unchanged.
Final documentation still requires its own CI/Sonar checks before merge.
Progress remains 56%; this is shared registry intake for upcoming user flows.

PR #13 merged at `4a3369b` after final head `58aaeb1` passed CI, Sonar and an
OK quality gate with zero unresolved issues. Runtime remains the live-tested
`056ca87`; later changes in that PR were documentation only.

<a id="topic-47"></a>

## Panel contract handoff

Panel PR #41 is open at
https://github.com/serbo26-lab/s-ui-node/pull/41. It adds a read OpenAPI proposal,
synthetic fixtures, static validation and an explicit entitlement acceptance
boundary. Its current head `c85e444` passes contract checks, workflow validation,
lint, test, race, restricted-node SSH and IP-control checks. Sonar passes with
zero new issues; the former binary-distribution installation finding was fixed
without an exclusion. The proposal does not implement routes or change the
deployed panel, and is intentionally not merged. Actual API implementation and
the additional complete-screen projections remain a live integration dependency.

<a id="topic-48"></a>

## Support lifecycle checkpoint

`feat/support-lifecycle` introduces migration 6 and the legacy-compatible
ticket/message model with atomic intake and explicit close/reopen rules.
Creation, incoming-message receipt and notification intent commit together;
notes remain private and do not move the 48-hour waiting-for-user deadline.
Focused tests currently pass 49 cases, including nullable historical values and
cross-ticket notification-reference rejection. Shared policy constants retain
the agreed intervals; compound foreign keys keep message receipts and delivery
intent attached to their own ticket. The final local suite passes 350 tests at
97.32% statement/branch coverage; Ruff and strict mypy pass. CI/Sonar checks and
Telegram workflow implementation remain pending.
Progress stays at 56%; this component alone is not a completed support scenario.
Details, source evidence and migration limitations are in support.md.

PR #14 merged at `7188e6d` after final head `9a83804` passed both required
checks, an OK Sonar quality gate and zero unresolved issues. The application
runtime remains `056ca87`; support domain operations are not yet wired to
polling or a delivery worker.

<a id="topic-49"></a>

## Shared input coordination

PR #15 merged at `c2c44d8` after exact head `fa3a27a` passed Python quality,
Sonar and an OK quality gate with zero unresolved issues. Thirty-four focused
cases pass; its full local suite passed 384 tests at 97.44% coverage. Migration
7 adopts existing FAQ input/preview drafts without changing text, entities,
targets or return tokens; unknown historical Update IDs stay explicitly zero.
Short-lived actor cursors prevent delayed callbacks from reviving an older
workflow after finish/cancel while permitting Telegram's weekly ID reset.
Feature hooks, domain writes and ordering roll back together. The primitive
was not deployed as an intermediate runtime.

Branch `feat/faq-input-coordination` now connects
FAQ to the common lifecycle and carries real Update IDs from aiogram. Whole
actor intake is serialized before filters; the per-actor lock is task-reentrant
and still independent across actors. Invalid input retains the draft but
advances ordering. Sixteen focused cases pass for source boundaries, immediate
answers, rollback, restart, cross-feature cancellation and intake locks. The
full local suite passes 400 tests at 97.36% statement/branch coverage; Ruff,
formatting and strict mypy pass. Runtime head `d77e00c` passed both required
checks, an OK quality gate and zero unresolved issues before test deployment.
Real Telegram Desktop input established a positive Update ID, survived an
actual service restart and reached the same unpublished FAQ preview. Cancel
returned to the original management card and removed the input context in the
same transition as the draft cancellation. FAQ content/revision and the test
panel process were unchanged. The service is active with zero automatic
restarts. The completed rehearsal receipt remains in private operational storage;
its guarded launcher is `verify_input_routing.py`.
The final documentation commit requires its own CI/Sonar before merge.
Progress remains 56%; this consolidates input for upcoming support forms.

PR #16 merged at `ab7926e` after exact head `e4c8640` passed both required
checks, an OK quality gate and zero unresolved issues. The deployed test runtime
remains the live-verified `d77e00c`; subsequent changes were documentation.

<a id="topic-50"></a>

## Repository data correction

Operational addresses, Telegram identities and workstation paths were
incorrectly included in documentation and fixtures. Branch
`fix/synthetic-repository-data` replaces them with invented fixtures or private
deployment settings. The independently configured prototype identity guard is
retained; no live identity is compiled into code. CI now checks tracked text
without echoing rejected data. Rules are in data-handling.md and AGENTS.md.
The affected PR description was also corrected; reviewed descriptions and
comments no longer contain the identified operational values.

Historical refs still retain earlier values. Their private inventory is kept
outside Git; current-file remediation does not claim to erase history or caches.
Source history publication needs a separate coordinated cleanup. Product
progress stays at 56%; privacy remediation takes priority over new features.

Local verification passes 406 tests with 97.42% statement/branch coverage,
including the new private-identity guard and repository-data checks. Ruff,
formatting and strict mypy pass. The current tracked tree passes the data check;
the standard dependency origins were checked as well. A verified private Git
recovery bundle and remote-ref/protection inventory are stored outside Git.
Published history has not been rewritten, and its cached copies are not claimed
removed. CI/Sonar of the remediation PR remains pending.

PR #18 merged at `b927466` after exact head `97882b8` passed CI, Sonar,
an OK quality gate and zero unresolved issues. Current main is sanitized;
historical cleanup remains separate. Live operational records stay private.

<a id="topic-51"></a>

## Support directory checkpoint

Branch `feat/support-directory` adds owner-scoped ticket paging/search and
migration 8 for per-actor displayed-message receipts. Pages retain agreed
status priority, public activity and ID ordering without a fifty-record cap.
Search reuses current customer usernames while preserving historical snapshots;
ticket-number/TGID ambiguity and literal Unicode subject search are explicit.
History/list reads do not mark messages shown. Exact display receipts protect
new and unshown history, exclude private notes and remain independent across
administrators. Twenty-seven focused SQLite cases pass, including a 65-ticket
directory and schema-7 upgrade retaining current FAQ input. The full local
suite passes 427 tests with 97.48% statement/branch coverage; Ruff, formatting
and strict mypy pass. CI/Sonar and Telegram wiring remain pending. This branch
is not deployed on its own. Progress stays at 56%.

PR #17 merged at `a6ed03a` after rebased head `3479ab1` passed CI, Sonar,
an OK quality gate and zero unresolved issues on the sanitized main. The
privacy runtime `97882b8` was deployed only to the dedicated test service;
its private identity guard matches configuration and a real Desktop `/admin`
received the normal response. No deployment identities were added to Git.
Historical cleanup remains prepared locally and awaits a publication decision.

<a id="topic-52"></a>

## Support media input checkpoint

Branch `feat/support-history-media` introduces shared native message extraction,
neutral attachment references and a versioned support-album codec. A targeted
legacy check confirmed the original `media_group` kind and JSON shape, which
remain readable without rewriting historical records. New albums retain each
caption and its native metadata, including repeated text. Thirty-five focused
media cases and the FAQ input regression pass. The native renderer is being
prepared separately on top of this input boundary. Full CI/Sonar of the input
component and complete support workflows remain pending. Progress stays at 56%.

PR #19 merged at `58c4d3b` after exact head `54038ae` passed both required
checks, an OK quality gate and zero unresolved Sonar findings.

<a id="topic-53"></a>

## Native media rendering checkpoint

Branch `feat/native-support-media` adds lossless Rich Text/Message rendering and
ordinary attachment delivery plans. Runtime head `1c4ad15` passed exact-head
CI/Sonar with an OK gate and zero unresolved findings. Real Bot API acceptance
covered photo, document, video, audio and voice, formatted captions, a complete
long-caption continuation and native quote/code blocks. Desktop displayed the
combined card and opened its photograph. Playback and mobile acceptance remain
pending. Fourteen synthetic messages were removed using their private recorded
receipts; no deployment identities or file references were committed. The final
documentation revision requires its own CI/Sonar before merge. This rendering
boundary does not complete the support UI or delivery worker. Progress is 56%.

PR #20 merged at `5eab808` after final head `1433cf1` passed CI, Sonar,
an OK quality gate and zero unresolved findings. Its runtime remains the
live-verified `1c4ad15`; the final commit changed documentation only.

<a id="topic-54"></a>

## Incremental support albums checkpoint

Branch `feat/durable-support-albums` adds migration 9 and transactional per-part
intake without a completion timer. Original album parts survive restart and
retain source order, entities and metadata; late files enrich the same logical
message without reopening a ticket or creating another notification. Exact
rendered revisions prevent an older presentation from clearing a newer file.
The source-receipt API selects only the sender's accepted files within that
revision and does not delete input. Live-photo compatibility still images are
explicitly rejected instead of losing motion silently.

Local verification passes 523 tests at 97.50% statement/branch coverage,
including concurrency, restart, late-file/context isolation, role revocation,
atomic rollback, display races and schema-8 upgrade. Ruff, formatting and strict
mypy pass. CI/Sonar of the PR remains required. Forms, polling integration and
the delivery worker remain pending, so overall progress stays at 56%.

PR #21 merged at `1987760` after exact head `d8b8a94` passed both required
checks, an OK quality gate and zero unresolved Sonar findings.

<a id="topic-55"></a>

## Support input forms checkpoint

Branch `feat/support-input-forms` adds migration 10 and coordinator-backed
topic/message forms. A prompt creates no empty ticket. One explicit submission
commits the original content, posting receipt, delivery/presentation intents and
completed input together. Invalid input rolls back attempted domain writes
before advancing ordering; unexpected storage errors leave the whole update
retryable. Restart, source ownership, current administrator rights, old-prompt
cancellation, ticket lifecycle changes and first album elements are covered.
Final rule rejection retains the actual cooldown time.

The full local suite passed 547 tests at 97.45% statement/branch coverage before
the additional cooldown-detail case. The focused form suite includes that new
case. Ruff, formatting and strict mypy pass. PR CI/Sonar remain required. No
polling router, notification sender or original-input deletion is introduced by
this component. Progress remains 56% until the support scenario is completed.

PR #22 merged at `b02b1a1` after final head `05f0f43` passed both required
checks, an OK quality gate and zero unresolved Sonar findings. All 25 focused
form cases pass, including the final cooldown-detail regression.

<a id="topic-56"></a>

## Shared navigation input policy

Branch `feat/navigation-input-policy` replaces FAQ-specific cancellation
conditions in the composition root with destination registration metadata.
Current role checks precede policy selection; input-start handlers retain their
atomic coordinator transition and unrelated Close does not cancel newer input.
Nine focused dispatcher cases cover ordinary navigation, retained prompts,
input-start actions, source Update IDs, authorization, stale cancellation and
registration snapshots. The existing FAQ dispatcher regressions are included.
Final CI/Sonar remain required. Progress stays at 56%.

The dedicated runtime `1c4ad15` also passed a private native-history capability
probe: complete 8,192/32,768-character paragraphs, a 6,000-character photo caption
and adding/removing media while retaining the message ID. Its two synthetic
messages were removed by recorded receipt. This is API evidence, not completed
support-screen or mobile acceptance; no deployment identities were committed.

PR #23 merged at `6820d5c` after exact head `37513d4` passed both required
checks, an OK quality gate and zero unresolved findings.

<a id="topic-57"></a>

## Durable Telegram delivery checkpoint

Branch `feat/durable-telegram-delivery` adds migration 11 and ordered frozen
delivery requests with lease-specific known-result receipts. Concurrent workers
cannot claim the same active step. Interrupted new sends remain ambiguous;
fixed-message edits/deletes can retry their final state with a bounded attempt
count. Native payloads and explicit SDK defaults survive restart. Feature
eligibility is checked before work and again before network I/O.

Forty-seven focused SQLite/transport cases pass at 97.33% component coverage,
including restart, lost acknowledgements, timeout, rate limiting, revocation,
cancellation, changed-plan conflicts and result-persistence failure. Ruff and
strict mypy pass. The full local suite passes 604 tests at 97.45% statement/branch
coverage. PR CI/Sonar remain required. This component
is not yet wired to support presentation or counterpart notifications, so it
does not by itself advance the completed-scenario percentage beyond 56%.

PR #24 merged at `979bce4` after exact head `deab24d` passed both required
checks, an OK quality gate and zero unresolved findings. Forty-seven focused
delivery regressions passed after the final exception-handler correction.

<a id="topic-58"></a>

## Support presentation builders

Branch `feat/support-screens` builds owner/admin directories and full native
history from SQL, including current usernames, chronological whole-message
paging, actual media and complete ordinary fallback plans. A shared link helper
and rich variable substitution retain clickable TGIDs with template formatting.
Ticket/identity/history reads share one snapshot; notes are filtered before
customer paging and inaccessible media never becomes a display candidate.
Timezone output uses the selected IANA zone with a pinned data fallback.

The full local suite passes 631 tests at 97.43% statement/branch coverage.
Presentation cases cover owner isolation, query/cursor retention, renamed/removed
usernames, notes, all five media kinds, repeated captions, long historical text,
unavailable media, system events and timezone output. Ruff, formatting and strict
mypy pass. Required CI/Sonar remain pending. The polling controllers, durable
presentation worker and complete live support scenario remain unfinished.
Verified overall progress stays at 56%.

PR #25 merged at `38a36fa` after exact head `26cacd9` passed both required
checks, an OK quality gate and zero unresolved findings. Twenty-five focused
presentation regressions passed after the final asynchronous-loop correction.

<a id="topic-59"></a>

## Support publication integration in progress

Branch `feat/support-history-publication` reuses inert screen preparation and
adds migration 12 for frozen primary/fallback history plans and exact semantic
display receipts. Partial or stale presentation never clears unseen counters;
known footer delivery and binding precede controls and old-card cleanup.
Unselected fallback work is stopped, while proof survives navigation expiry.
Media-dense pages adapt by whole records to keep complete delivery plans bounded.

The current focused publication/delivery/presentation checks pass 86 cases;
the combined set including the existing FAQ browser passed 110 before the
additional interrupted-access regression. Ruff and strict mypy pass. Full
CI/Sonar of the initial persistence checkpoint remained required. Runtime wiring
and live evidence are recorded below. Progress remains 56%.

The working branch now also composes the history publisher, explicit-lifecycle
worker, shared administrative home and owner/admin read controllers. Fifty-seven
targeted dispatcher, publication, FAQ and prototype checks passed before the
additional recovery cases. The full local suite then passed 677 tests at 96.20%
statement/branch coverage. These verify current authorization, note visibility,
complete fallback, paging, source restoration after reconstruction and Close
without ticket deletion. Head `5630335` subsequently passed both required checks,
an OK Sonar gate and zero unresolved findings. Thirty affected cases passed
after its final Sonar corrections.

The dedicated runtime `5630335` passed API/Desktop read-flow acceptance. Real
callbacks opened the administrative directory, full media history and an older
chronological page after a service restart, then restored the source directory.
Owner mode exposed only the owner's ticket and excluded its internal note,
including when the owner was also an administrator. A three-photo ordinary
fallback retained every caption, confirmed its final footer and removed its
companion messages on directory return. FAQ rows were unchanged; both synthetic
tickets were closed after the rehearsal. The test panel stayed unchanged and
the bot had zero automatic restarts. Playback and mobile acceptance were not
performed.

The final hardening additionally retires the loading context when fallback
controls complete, through the shared navigation retirement helper. Its exact
head passed 68 targeted navigation/publication/browser regressions and still
requires CI/Sonar and a live fallback recheck before merge. Support forms,
search and counterpart notifications remain
unfinished, so overall progress stays at 56%.

PR #26 merged at `6195f0d` after final head `c027e6a` passed both required
checks, an OK quality gate and zero unresolved findings. Its dedicated runtime
passed a real API fallback recheck: loading callbacks were invalid, final
footer controls remained valid, recorded UI cleanup completed and FAQ data was
unchanged. Migration 12 is now deployed on the test host and is immutable.

<a id="topic-60"></a>

## Support message workflow in progress

Branch `feat/support-message-workflow` starts from `6195f0d`. It will connect
existing owner creation/reply and administrative note forms to shared input
routing, SQL-backed prompts and recoverable sender presentation. No new input
registry or notification state machine will be introduced in handlers. Domain
posting remains committed before any Telegram work. Unknown delivery outcomes
must not trigger a second fallback presentation or delete accepted originals.
Search, lifecycle controls and counterpart delivery remain separate pending
work. This branch is not deployed; overall progress remains 56%.

The working implementation now includes SQL-backed creation/reply/note prompts,
specific-form cancellation, atomic sender-intent selection and bound late-album
routing. Migration 13 conditionally binds the saved message's publication to its
actual source card in the same commit, preventing a restart from selecting a
second representation or overwriting another screen. Existing migrations 1–12
remain unchanged. A targeted dispatcher/regression run is in progress; full
checks, PR delivery and live form acceptance are still required.

PR #27 contains the message workflow. Twenty-four focused form/sender cases
passed before additional atomic-commit and schema-12 upgrade regressions. The
first full run passed 704 cases; its two failures were old expected migration
lists without version 13. Both expectations were updated explicitly. The run
also exposed a SQLite open-cancellation warning: connection acquisition and close
now preserve resource ownership through cancellation, with a real worker-thread
regression and transaction rollback check. Exact final checks and live form
acceptance remain pending; this is not additional completed-scenario credit.

Final local verification passed 710 tests at 95.65% statement/branch coverage
without the SQLite resource warning. Fifty-seven focused cancellation,
migration, sender and publication cases passed after the fixes. Head `f76690b`
passed Python quality, SonarCloud analysis, an OK gate and zero unresolved
findings, then ran on the dedicated test host.

Live API/Desktop acceptance created a ticket from a topic and a bold-formatted
message. A reply prompt survived a real service restart and saved one reply to
the same ticket. An administrative note was saved and shown privately; an
owner-scoped history read excluded it, no public-answer deadline was introduced
and no counterpart intent was created for the note. All three sender
presentations completed and input contexts finished. Known bot prompts were
removed after display, while originals remained. The synthetic tickets were
closed after verification. FAQ rows and the test panel were unchanged; the
service had zero automatic restarts. Migration 13 is now deployed and immutable.
Mobile and live incoming-album acceptance were not performed; late-part routing
and displayed-revision refresh have dispatcher coverage.

The remaining PR changes record this evidence only. Exact final CI/Sonar remain
required before merge. Search, lifecycle UI, counterpart delivery, source-input
cleanup and complete support acceptance are still pending. Overall verified
progress stays at 56%.

PR #27 merged at `69f93f5` after final head `2a87a2c` passed both required
checks, an OK quality gate and zero unresolved findings. Its code is identical
to the live-tested `f76690b`; the final commit records acceptance only.

<a id="topic-61"></a>

## Support search and lifecycle in progress

Branch `feat/support-search-lifecycle` starts from `69f93f5`. Search reuses the
shared coordinator and current directory predicates. Close/reopen controls
require a revision-bound confirmation and restore the existing complete history.
See [support-navigation.md](support-navigation.md) for semantics. Initial strict
typing and lint pass; dispatcher regressions are running. No new revision is
deployed and overall progress remains 56%.

Initial integration passed 74 dispatcher/input/form regressions. The final
focused set passed 44 search/lifecycle/presentation cases, including exact query
return paths, invalid input, owner isolation, restart, confirmation cancellation,
stale revision, duplicate callbacks, current role revocation, actual reopen
cooldown and the one-active-ticket rule. Ruff, formatting and strict mypy pass.
Required final CI/Sonar and live navigation acceptance remain pending.

PR #28 code head `6bbb80a` subsequently passed Python quality and SonarCloud,
an OK quality gate and zero unresolved findings. Its dedicated API/Desktop
rehearsal restored a pending search after a real restart, selected an exact
ticket, confirmed one reopen and one close, then returned to the same query.
Original history, native entities and FAQ rows were unchanged; input finished.
The initial launch had one automatic recovery after a Telegram connection reset.
The controlled restart for the search test then started successfully. No panel
or production resources were changed. Final documentation checks remain required;
overall verified progress stays at 56% until complete support acceptance.

PR #28 merged at `471e86b` after final head `3bb23c0` passed both required
checks, an OK gate and zero unresolved findings. Its final changes record the
live acceptance only; the verified runtime code remains `6bbb80a`.

<a id="topic-62"></a>

## Support recovery scheduling in progress

Branch `feat/support-delivery-fairness` selects the first incomplete delivery
step before applying batch limits. Deferred work and live leases do not occupy
a runnable batch. Finished jobs remain eligible for their feature's completion
receipt, and expired leases retain uncertainty recovery. Generic delivery,
history publication, sender presentation and UI cleanup share the same fixed
SQL predicates. No migration or infrastructure change is introduced. All 89
focused delivery, backlog, ordering, lease, sender and publisher regressions pass,
along with Ruff, formatting and strict mypy. PR #29 merged at `215f078` after
exact head `4bcdb83` passed full Python quality CI, SonarCloud, an OK gate and
zero unresolved findings. Overall verified progress remains 56%.

<a id="topic-63"></a>

## Support display choice in progress

The next branch adds an explicit ordinary-message history view through the
existing durable publisher. It preserves complete text/media, role scope,
chronological paging, sender reply and source return after restart. A compact
view remains selectable, and replacement cleanup retains known-result proof.
No migration or panel operation is involved. All eight new mode regressions
pass, including full media, long-page recovery, restart, source return, sender
reply and unknown sends. The preceding combined run passed 48 other scenarios;
its long-page test now waits for the actual worker and cleanup completion.
Formatting, Ruff and strict mypy pass. Final CI/Sonar and live acceptance remain
required. Overall verified progress stays at 56%.

PR #30 runtime `6e0aef7` passed full Python quality CI, SonarCloud, an OK gate
and zero unresolved findings before dedicated deployment. API/Desktop acceptance
showed complete ordinary media history, preserved ordinary paging after a real
service restart, returned to the latest page and compact view, and restored the
exact filtered directory. Owner scope excluded private notes. Original history
and FAQ rows were unchanged. Initial deployment had zero automatic restarts and
the test panel was unchanged. Mobile acceptance is still unverified. Final
documentation checks remain required; overall verified progress remains 56%.

PR #30 merged at `125877e` after final head `51239cb` passed full CI, Sonar,
an OK gate and zero unresolved findings. Runtime code remains the verified
`6e0aef7`; the final commit records acceptance only.

<a id="topic-64"></a>

## Inline support reply in progress

The agreed single-card reply workflow still required removal of the extra reply
prompt. Branch `feat/support-inline-reply` changes only lower history controls,
retains the exact one-shot form/source and queues fixed-target markup recovery.
It also protects ordinary-history companions while input or a replacement is
unfinished. Administrative entry scope is kept for one's own ticket while
public posting retains the user role. Focused integration tests are running;
CI/Sonar and live acceptance remain pending. Initial integration passed 63
support/form/display/sender regressions. All 14 dedicated inline cases also
pass: same-card reply/note/help/cancel, original entities, invalid media, crash
before controls, restart, revoked/expired/cancelled work, exact source takeover,
owner/admin scope and retained ordinary companions during delayed replacement.
Formatting, Ruff and strict mypy pass. Overall progress remains 56%.

PR #31 code `b980ca2` passed full Python quality CI, SonarCloud, an OK gate and
zero unresolved findings before dedicated deployment. API/Desktop acceptance
kept the same history message through Reply, a real restart, one saved public
reply and cancelled note input. SQL confirmed one completed sender presentation,
no duplicate answer or cancelled note message, preserved original history/FAQ,
and finished input. The synthetic ticket was closed afterward. Deployment had
zero automatic restarts; panel and production resources were unchanged. Final
documentation checks remain required. Overall verified progress stays at 56%.

<a id="topic-65"></a>

## Runtime support closure in progress

Branch `feat/support-closure-runtime` connects the existing transactional
48-hour rule to dispatcher-owned polling. Checks run at startup and at most
once per 30 seconds, with bounded batches and no work in read handlers.
Maintenance, sender and history operations isolate failures. No schema, panel
or posting-rule changes are introduced. Ruff, formatting and strict mypy pass;
runtime boundary, pacing, deadline, restart and failure regressions are running.
Notification delivery remains unfinished. Overall verified progress stays 56%.

PR #31 merged at `5e40492` after final head `74d39b7` passed full CI, Sonar,
an OK gate and zero unresolved findings. Its runtime remains the live-verified
`b980ca2`. Closure integration passed 45 existing publisher/inline/runtime cases;
all 12 dedicated closure regressions pass after correcting two fixture setup
errors. The focused set covers exact deadlines, waiting-party exclusions,
public/private deadline changes, pacing, bounded continuation, restart,
concurrent workers and independent recovery after failure. Required CI/Sonar
and real polling acceptance remain pending.

PR #32 runtime `ad1831e` passed full Python quality CI, SonarCloud, an OK gate
and zero unresolved findings before dedicated deployment. The real background
worker closed a due synthetic ticket, preserved waiting-administrator and
recent-answer tickets, then survived a real restart with one system record and
one owner-only closure intent. History and FAQ were preserved; all synthetic
fixtures were closed after acceptance. Initial deployment had zero automatic
restarts and the panel was unchanged. Final documentation checks/merge remain
required. Overall verified progress remains 56%; notification delivery is still
unfinished.

PR #32 merged at `ac8c16e` after final head `8a6e725` passed full CI, Sonar,
an OK gate and zero unresolved findings. Its runtime remains `ad1831e` and the
post-restart test identity/service check passed.

<a id="topic-66"></a>

## Counterpart notification delivery in progress

Branch `feat/support-counterpart-notices` introduces candidate migration 14
for per-intent audience resolution and per-recipient frozen delivery jobs.
Resolution and job selection share a transaction; current roles will still be
rechecked by the delivery layer. Private notes create no work, the sender is
excluded from administrative plans and closure targets only the owner. Recipient
resolution is stable across concurrent/repeated requests. Sixteen focused cases
pass, including rollback, forged/expired context, ownership and more than a batch
of delayed jobs. Formatting, Ruff and strict mypy pass.

Network delivery, confirmed controls, notice replacement/Open, incoming history
refresh and runtime wiring are still being implemented. Migration 14 is not
deployed; migrations 1-13 remain immutable. No completed notification scenario
or progress credit is claimed. Overall verified progress stays at 56%.

Notification transitions now require known send and control receipts before
activation or old-notice cleanup. Eight transition tests pass, including
out-of-order completion, an already-opened notice, unknown sends, live leases,
access denial and superseded bindings. The combined notice/customer/WAL set
passes 54 cases. Initial full CI exposed two fixed schema-version expectations;
those expectations now include candidate version 14. Three test-clarity Sonar
findings were corrected. Final CI/Sonar, runtime delivery/Open/refresh and live
acceptance are still pending. Migration 14 remains undeployed.

The authorized notice publisher now uses current access/roles, ticket ownership,
frozen sends, confirmed controls and replacement cleanup through shared jobs
and actor locks. Nine publisher cases pass, covering fresh alerts with an open
history, private-note exclusion, sender-excluded administrative recipients,
owner-only closure, expired context, role/access loss, unknown sends/restart
and target reuse. Its application wiring, Open conversion and incoming refresh
are still unfinished. Earlier head `f387233` passed full CI/Sonar with zero open
findings; newer delivery changes require their own checks. No new runtime or
migration has been deployed.

Cross-message replacement now detaches only the confirmed old history or its
finished inline generation, while retaining historical Back context. Explicit
root-deletion rejection queues empty markup without claiming physical deletion;
unrelated reused targets remain protected. The combined replacement, publisher,
display-mode and inline set passes 49 cases. Head `a49be16` passed full CI/Sonar
with zero unresolved findings before these replacement changes. Final checks,
notice Open integration, incoming refresh, application wiring and live acceptance
remain required. Overall verified progress stays at 56%.

Notice Open now converts the known message through a typed shared publication
source. Its directory return target, chosen plan and exact source binding
survive restart without a second unknown send. Seven composed callback cases
pass for conversion, owner privacy, filtered return, unknown fallback/restart,
transaction rollback, recipient isolation and dismissal during a reply. The
shared-source refactor passed 36 sender/inline/delivery regressions; the later
worker wiring passed 26 inline/closure cases after the test transport gained
explicit per-message focus and separate content/markup storage. A notification
or old-UI cleanup must not be mistaken for changing the user's selected history.

The notification worker is now composed in this candidate. Incoming automatic
history refresh, final broad integration, exact CI/Sonar and dedicated live
acceptance remain unfinished. Test runtime stays on schema 13 / `ad1831e`;
candidate migration 14 is not deployed. Overall verified progress remains 56%.

Automatic native history refresh and inline body refresh are implemented in the
PR #33 candidate. Automatic work does not advance unseen-message receipts. A
normal refresh atomically selects one replacement against its exact source;
inline work keeps the form and frozen controls. Both use shared delivery leases
and actor locks. Ordinary/unsupported histories keep their content and rely on
the separate notice/Open path. Source validation revision `44ae17e` passed full
Python quality CI and Sonar with zero unresolved findings before these newer
refresh changes. Focused refresh tests are running; final CI/Sonar, composed
regressions and real dedicated acceptance remain required. Migration 14 stays
undeployed, and verified overall progress stays at 56%.

All 18 focused normal/inline refresh cases pass, including same-card input,
unseen preservation, revision ordering, late album files, restart, transaction
rollback, access loss, expiry and unrelated target reuse. The album assertion
inspects the actual rendered media references rather than treating a photo as
visible text. Broader compatibility and final CI/Sonar remain pending.

The composed compatibility set passed 112 cases. Full Python quality CI for
f7a54aa also passed at 95% coverage. Sonar reported two functions just above
the complexity threshold and one exception-test construction. Shared source
ownership and explicit-display receipt helpers now remove those findings
without changing policy. The revised head requires its own CI/Sonar results
before dedicated deployment.

<a id="topic-67"></a>

## Support notification acceptance

Runtime `1568199` passed all 834 CI tests at 95% coverage, SonarCloud, an OK gate
and zero unresolved findings before dedicated deployment. The final focused
publication/refresh set passed 31 cases; the preceding compatibility set passed
112 cases. The bounded refresh check cursor also keeps skipped sources from
occupying every batch without advancing display receipts.

API/Desktop acceptance verified notice Open in the known message, incoming
body refresh with an unchanged reply form and unseen count, a real restart,
one saved answer, newer-notice replacement, owner privacy, real background
closure and its owner-only notice, another restart and directory return. All
pre-existing message rows and FAQ were preserved; both synthetic tickets were
closed after acceptance. The initial deployment and controlled restarts had
zero automatic restarts. The test panel was unchanged.

Migration 14 is now deployed and immutable. Runtime stays on `1568199`; final
documentation checks and PR #33 merge remain pending. Core support and its
notifications add two verified points, bringing overall progress to 58%.
Original-input cleanup, shared profile/catalog/payment/admin scenarios,
independent-account/mobile acceptance and migration remain required. Production
and its token have not been used.

PR #33 merged at `7942411` after final documentation head `e853a32` passed
Python quality CI, SonarCloud, an OK gate and zero unresolved findings. The live
test runtime remains the verified `1568199` / schema 14.

<a id="topic-68"></a>

## Original input cleanup in progress

Branch `feat/support-input-cleanup` adds candidate migration 15. Accepted
topic/body/late-album ownership is recorded with intake; accessible history
references and a subject hash establish explicit cleanup proof. Confirmed
publication completion selects fixed original-message deletion jobs, separate
from bot UI artifacts. The worker shares current access checks, actor locks,
leases and bounded retries. Existing sources are not guessed or backfilled.
Initial ten source/cleanup cases passed; broader and revision/upgrade tests are
running. CI/Sonar and real dedicated acceptance remain required. Schema 15 is
undeployed, and overall verified progress remains 58%.

The first expanded run passed 67 cases and exposed two obsolete test setups:
one prohibited all original cleanup instead of separating it from prompt cleanup;
the other ran modern intake against a deliberately old schema. The former now
requires complete original-source proof and rejects UI-artifact ownership. The
latter explicitly seeds the historical saved form and posting receipt before
upgrade. All 16 focused source/cleanup and corrected compatibility cases pass,
including late-album revision boundaries, ordinary-footer proof, restart,
unknown fixed deletes, ownership and schema-14 no-backfill behavior. Final CI,
Sonar and dedicated acceptance are still pending.

<a id="topic-69"></a>

## Original input cleanup acceptance

Runtime `5362ce6` passed all 848 CI tests at 95% coverage, SonarCloud, an OK gate
and zero unresolved findings before dedicated deployment. The local source,
cleanup, inline, notification, storage and migration compatibility set passed
95 cases. An online snapshot of schema 14 passed integrity checks before upgrade.

The live API/Desktop rehearsal accepted a new synthetic reply, confirmed its
accessible history and source-deletion job, retained the answer in history and
removed the exact original. A real restart retained the receipt; a Telegram
forward probe then confirmed that the original no longer existed. Existing
message rows and FAQ were preserved, older sources were not enrolled, and the
synthetic ticket was closed afterward. Deployment and controlled restart had
zero automatic restarts; the test panel was unchanged.

Migration 15 is now deployed and immutable. Final documentation checks and
PR #34 merge remain pending; runtime stays on `5362ce6`. This adds one verified
point for original-input ownership/proof/cleanup, bringing overall progress to
59%. Live album/topic cleanup, mobile and independent-account acceptance remain
explicitly unverified. Shared profile/catalog/payment/admin scenarios and
migration remain required. Production and its token are unchanged.

PR #34 merged at `d1f4113` after final documentation head `d43aa5c` passed
Python quality CI, SonarCloud, an OK gate and zero unresolved findings. The live
runtime remains `5362ce6` / schema 15.

<a id="topic-70"></a>

## Shared profile preparation

Review of the actual profile entry identified an ownership dependency: replacing
an ordinary multi-message history with a compact profile must not clean its
companions before positive body/control delivery. Branch
`feat/screen-replacement-receipts` implements the shared compact-screen receipt
and carried source ownership in candidate migration 16. Current binding and
chat/message acknowledgements are checked, using common target validation with
the delivery runner. Focused and existing-screen regressions are running.
Migration 16 is undeployed; profile implementation and final checks remain
pending. Verified progress stays at 59%.

The initial compact/FAQ/history/delivery compatibility set passed 106 cases.
Two earlier FAQ unit mocks returned a boolean or an unconfigured mock for a
private edit; they now acknowledge the requested actual synthetic message.
Mixed compact/history ownership and held-delete scheduling were then added and
their focused regressions are running. Both publisher types share one source
lineage boundary. Current runtime and migrations 1–15 remain unchanged.

Mixed replacement, expired held-lease recovery and pre-limit cleanup fairness
passed a 33-case focused set. Schema-15 pending ownership upgrade, compact
replacement, customer migration and WAL compatibility passed 45 cases. Existing
pending work retains explicit source references and timestamps without a false
completion. Formatting, Ruff and strict typing pass; full CI/Sonar and dedicated
acceptance remain pending. The profile itself is still unimplemented.

<a id="topic-71"></a>

## Shared screen replacement acceptance

PR #35 runtime `faa4b7c` passed 863 CI tests at 95% coverage, SonarCloud, an OK
gate and zero unresolved findings. A schema-15 online snapshot passed integrity
checks before upgrade; migration 16 is now deployed and immutable.

The dedicated API/Desktop rehearsal injected a lost control acknowledgement
after a real compact replacement. Old ordinary-history companions survived
background work and a real restart. An actual Refresh callback confirmed a new
screen and released the companions while retaining the reused footer. Late stale
completion was rejected. Back restored the original ordinary page, query and
role; existing support messages and FAQ were unchanged. Deployment and controlled
restart had zero automatic restarts; the test panel was unchanged. This is
injected uncertainty, not evidence of a naturally occurring network outage.

Final documentation checks and PR merge remain pending. The shared customer
profile is next and remains unimplemented; overall verified progress stays at
59%. No production or production-token changes were made.

PR #35 merged at `0ca813c` after final head `333676f` passed Python quality CI,
SonarCloud, an OK gate and zero unresolved findings. Runtime stays on `faa4b7c`
with immutable schema 16.

<a id="topic-72"></a>

## Shared administrative profile implementation

Branch `feat/admin-customer-profile` adds the shared local profile reader and
renderer, an actual ticket-owner entry, administrative scope checks and exact
Back restoration. It reads the existing registry and actual support counts;
historical owners remain unregistered and unknown dates remain unknown.
Ticket navigation uses a typed owner constraint rather than ambiguous numeric
search. Common SQL copy/time formatting and customer mapping are reused.

Typing and lint pass; composed profile, identity, directory and search tests are
running. No schema change or deployment has been made for this feature. The
agreed subscription, payment, referral, restriction and other profile entries
remain required. Overall verified progress stays at 59%.

The focused profile/identity/search run passed 51 cases and exposed one overly
broad new test assertion: it prohibited the shared renderer's intentional bold
title. The corrected test checks the literal name's UTF-16 range instead. The
expanded profile, typed-owner pagination, support directory/search and shared
replacement compatibility run passed all 83 cases. Empty owner-scoped lists
also retain clickable TGID entities, and their search prompt states its scope.
Final CI/Sonar and dedicated acceptance remain required before merge.

<a id="topic-73"></a>

## Local profile and support return acceptance

PR #36 runtime `cce2e2b` passed all 888 CI tests at 95% coverage, SonarCloud, an
OK gate and zero unresolved findings before dedicated deployment. Sonar's two
initial findings were resolved by reusing a date-key constant and the existing
ticket control builder; seven selected transition cases passed afterward.

Actual Telegram API/Desktop actions exercised ticket → shared profile → Refresh
after a real restart → owner-filtered tickets → profile → original history. The
final history publication was confirmed complete, with its exact page and source
filter/query retained. Existing support messages and FAQ were unchanged. The
historical owner remained absent from the customer registry. Deployment and
controlled restart had zero automatic restarts; the test panel was unchanged.

No migration was introduced; applied schemas 1–16 remain immutable. Final
documentation checks and PR merge are pending. Full commercial profile data,
bot restrictions, customer/payment registry entries and remaining product
scenarios still require implementation. Overall verified progress stays at 59%.

PR #36 merged at `3c0192d` after final documentation head `181c37d` passed Python
quality CI, SonarCloud, an OK gate and zero unresolved findings. The dedicated
runtime remains `cce2e2b` / schema 16. The next branch,
`feat/catalog-foundation`, starts the commercial catalog design in
[catalog.md](catalog.md); no catalog schema or runtime changes exist yet.

Candidate migration 17 and `CatalogDrafts` now implement hidden draft creation,
formatted metadata, independent period terms and revision-guarded edits.
Period insertion and parent revision change are atomic. These methods reject
hidden/published live offers; no publication, deletion, group assignment or
customer/VPN operation is exposed. Prices explicitly use integer RUB minor
units and scale two; unlimited quota and reset policy are explicit.

The initial catalog/customer/WAL set passed 68 cases. A lint-only nested-context
warning was corrected; schema-16 upgrade, strict keys and availability-flag
regressions are being added. Schema 17 remains undeployed and editable; deployed
migrations 1–16 remain immutable. Progress remains 59% pending complete scenarios.

The expanded catalog/upgrade/customer/WAL/pending-screen set passed all 74 cases.
Ruff and strict typing pass across 195 source files. Schema-16 identity, rich and
deleted content, support history and pending screen ownership survive upgrade;
the new draft survives migration rerun. CI/Sonar and PR merge remain pending.
Runtime stays on `cce2e2b` / schema 16; the candidate is not deployed.

PR #37 code head `d29bfeb` passed all 931 CI tests at 95% coverage, SonarCloud,
an OK gate and zero unresolved findings. Final documentation checks and merge
remain pending. No candidate-17 deployment or complete catalog UI/sales
acceptance is claimed. Next, integrate draft editing through the shared input
coordinator using transaction-local domain commands, then verified group and
publication/usage guards. Do not nest repository transactions inside input
transactions or duplicate catalog SQL in handlers.

PR #37 merged at `7377943` after final head `c5ccb8e` passed Python quality CI,
SonarCloud, an OK gate and zero unresolved findings. Runtime stays on `cce2e2b`
/ schema 16; catalog schema 17 has not been deployed.

<a id="topic-74"></a>

## Administrative catalog metadata implementation

Branch `feat/catalog-admin-drafts` adds transaction-local catalog commands,
caller-owned input integration, bounded read projections, candidate metadata
form schema 18 and an administrative Sales/draft interface. Creation and rich
metadata changes require explicit preview/save. Save receipts prevent duplicate
creation and preserve a newer input context. Replayed actions still advance the
actor's update barrier. Source ownership and revision guards remain mandatory.

The transaction boundary passed 44 cases; form capture/save/cancel/replay and
rollback passed a 55-case set. The latest catalog/upgrade/form set passed 56
cases. Ruff and strict typing pass across 211 source files. Composed catalog and
profile compatibility tests are running. No PR or candidate deployment has been
made for this branch. See [catalog-editing.md](catalog-editing.md).

Period editing, real group selection/publication, usage guards, commercial
scenarios and the rest of the full goal remain required. Progress stays at 59%.

Composed catalog/profile compatibility passed 22 cases. An expanded 59-case
browser/query/form/transaction/identity/WAL set also passed, including a lost
post-save presentation: one draft remains saved and is recoverable from the
catalog without duplicate creation. Exact list-page return, literal names,
native description entities, cancellation, menu exit and role loss are covered.
Full CI/Sonar and real dedicated acceptance are still required.

<a id="topic-75"></a>

## Administrative catalog metadata acceptance

PR #38 runtime `946f139` passed all 960 CI tests at 94% coverage, SonarCloud,
an OK quality gate and zero unresolved findings before dedicated deployment.
An online schema-16 backup passed integrity verification before migrations
17–18 were applied. Applied migrations 1–18 are now immutable.

Real Telegram API/Desktop actions verified creation only after confirmation,
title editing with stable identity, native formatted-description staging/save
and exact catalog return after a controlled restart. A first real restart had
also preserved the creation prompt/input before capture. An expired title
preview correctly refused Save without changing the stored draft; the draft
could be reopened through a fresh administrator menu. Existing catalog, periods,
FAQ, support history and customer identity were preserved. One synthetic hidden
draft is retained privately on the dedicated bot for period-editor acceptance.

Deployment and both controlled restarts had zero automatic restarts. The test
panel was unchanged; production was not accessed. The detailed evidence and its
client limits are recorded in [catalog-editing.md](catalog-editing.md). Final
documentation checks and PR merge remain pending. Overall verified progress is
60%; full catalog periods, group selection/publication and commercial/runtime
scenarios remain part of the active goal.

PR #38 merged at `68b1b8d` after final documentation head `6f5d91d` passed Python
quality CI, SonarCloud, an OK gate and zero unresolved findings. Dedicated runtime
remains the accepted `946f139` / schema 18.

<a id="topic-76"></a>

## Independent period editing implementation

Branch `feat/catalog-period-forms` adds explicit partial period values and
candidate schema 19. Days, price, finite/unlimited quota, reset and availability
are staged independently; Save uses the existing catalog commands inside the
input transaction. Metadata and period forms reuse `FormSessions` for owner,
revision, input ordering and saved-result recovery instead of duplicating it.

The shared extraction passed 49 metadata/UI/value cases; the expanded
catalog/period/upgrade/customer/WAL set passed 91. The period/value/schema-18
upgrade set passed 42; 36 metadata/UI/period/upgrade cases passed after sharing
cancellation as well. Pending metadata previews and existing independent terms
survive the additive upgrade and migration rerun. Ruff and strict typing pass
across 218 source files. See [catalog-periods.md](catalog-periods.md).
No period Telegram interface or candidate-19 deployment is claimed. CI/Sonar
and remaining administrative/commercial scenarios are still required; progress
remains 60%.

PR #39 initial head `44bbbc4` passed all 1,002 Linux CI tests with 94% coverage.
Sonar feedback was addressed using explicit ASCII decimal matching and isolated
exception-test calls. The focused set passed 42 cases after the first correction,
and the final expiry/foreign-feature case passed. The final PR revision still
requires its own successful required checks, OK quality gate and zero unresolved
findings. No candidate-19 deployment is planned ahead of the Telegram adapter.

PR #39 merged at `f99af36` after final head `42c9c60` passed all 1,003 CI tests at
94% coverage, both required checks, an OK Sonar quality gate and zero unresolved
findings. Candidate schema 19 remains undeployed; runtime stays at schema 18.

Branch `feat/catalog-period-ui` adds bounded period projections and SQL-backed
list/card/review/prompt renderers. The query set passed 10 cases; the expanded
projection/presentation set passed 16. Strict typing passes across 222 source
files. Actual route/input/composition wiring and dispatcher/live acceptance are
still required; this is not a deployed period interface. Progress remains 60%.

The period candidate now wires its directory/card/form routes, shared input and
composition. Eleven period dispatcher cases and a metadata saved-receipt case
passed. Existing metadata dispatcher cases also passed after input extraction;
finite-period and formatted-description cases passed again after grouping shared
runtime dependencies. These tests exercise the actual composed application,
including disabled/reset terms, invalid/non-text replies, reconstruction,
conflict, preserved siblings, exact page return and post-commit display failure.
Ruff and strict typing pass across 227 source files. A private online schema-18
snapshot passed integrity verification; schema 19 remains undeployed. CI/Sonar
and real Telegram period acceptance remain required. Progress stays at 60%.

<a id="topic-77"></a>

## Independent period acceptance

PR #40 runtime `b78be80` passed all 1,026 CI tests at 95% coverage, both required
checks, an OK Sonar quality gate and zero unresolved findings before dedicated
deployment. A verified online schema-18 snapshot preceded migration 19; applied
migrations 1–19 are now immutable. Upgrade verification preserved all old SQL
copy and catalog/FAQ/support data. The test panel was unchanged.

Actual Telegram Desktop actions verified a new period's prompt/input through
a real restart, staged finite/reset/disabled terms, confirmation-only creation,
editing the same stable key, explicit unlimited quota with reset clearing and
enabled availability. A second real restart retained the saved result, and Back
restored the exact period directory with a completed screen receipt. Both
restarts had zero automatic restarts. Old catalog metadata, periods, FAQ, support,
copy and customer identity were preserved. A recognized prototype copy default
was revised explicitly for the rehearsal after normal seeding had preserved it.

The flow and remaining client limits are recorded in [catalog-periods.md](catalog-periods.md).
One synthetic hidden period is retained on the dedicated test bot. Production
was not accessed. Final documentation checks and PR merge are pending. Overall
verified progress is 61%; publication/group selection, usage guards, commercial
flows and the remaining full goal stay open.

PR #40 merged at `1a15077` after final head `f8cf9ec` passed all 1,026 CI tests at
95% coverage, both required checks, an OK Sonar quality gate and zero unresolved
findings. Dedicated runtime remains the accepted `b78be80` / schema 19.

<a id="topic-78"></a>

## Panel group projection coordination

Branch `feat/panel-profile-projections` extends the proposed read adapter with
required assigned-location availability and effective group IP-limit states,
plus direct selected-profile reads. Source inspection at refreshed panel
`1104c59` confirms exact string group membership and explicit-zero/default IP
inheritance. It does not provide a versioned integration projection or scoped
API route. No group registry, credentials or infrastructure logic is introduced
in the bot to compensate for that missing implementation.

The fixture-backed panel suite passed 61 cases; Ruff and strict typing pass.
The coordinated panel OpenAPI proposal has five reads and passed 11 static
validation tests with synthetic examples. Both catalog selection/publication
and live read acceptance still require the actual panel API. No new percentage
is assigned for a proposed contract alone; the full goal remains at 61%.

Bot PR #41 merged at `9c75d25` after head `0d472ea` passed all 1,050 CI tests at
95% coverage, both required checks, an OK Sonar quality gate and zero unresolved
findings. Panel PR #41 remains open at `ec1b97a`: all eight reported checks
succeeded, including the 11 static bot-contract cases. It is still a proposal,
without endpoints, deployment or authorization to merge the panel PR.

<a id="topic-79"></a>

## Confirmed draft group binding implementation

Branch `feat/catalog-group-binding` adds candidate schema 20 and a confirmed
mapping use case through the panel read port and shared form sessions. It
rechecks group facts outside SQL writes, then commits the mapping, parent
revision, input completion and receipt atomically. Live-offer migration and
publication are separate required work. This feature is not exposed in Telegram.

The initial binding set passed 19 cases; the expanded binding/upgrade/customer/
WAL set passed 56. This includes source expiry during I/O, changed group facts,
concurrent confirmation, post-write rollback, draft rebinding, preserved newer
input and a pending schema-19 period prompt surviving upgrade. The final binding
set passed 25 cases, including bounded revision validation and concurrent
saved-receipt recovery after remote validation fails. Ruff and
strict typing pass across 232 source files. See
[catalog-group-binding.md](catalog-group-binding.md). Schema 20 is undeployed;
runtime remains `b78be80` / schema 19. Overall progress stays at 61%.

PR #42 head `e0ee851` passed all 1,075 CI tests at 95% coverage, both required
checks, an OK Sonar quality gate and zero unresolved findings. Final
documentation checks and merge are pending. The binding remains unwired and
schema 20 undeployed; no real panel, group-selection UI or publication acceptance
is claimed. Overall verified progress remains 61%.

PR #42 merged at `6a4d039` after final head `660fe50` passed all 1,076 Linux CI
tests at 95% coverage, both required checks, an OK Sonar quality gate and zero
unresolved findings. Runtime remains the accepted schema-19 revision. The next
candidate adds optional scoped-read configuration and confirmed group selection;
its verification is recorded in [catalog-group-interface.md](catalog-group-interface.md).
No installed API or group-selection acceptance is claimed. Progress stays 61%.

The group-interface candidate passed 52 focused group dispatcher/directory/domain
cases and 26 configuration/runtime cases. Existing metadata and period
dispatcher checks passed after shared review-input extraction. Ruff and strict
typing pass across 237 source files. A configured client remains a read-only
adapter for the proposed API; no installed endpoint or credential fallback is
assumed. CI, Sonar and live acceptance remain pending. Progress stays at 61%.

PR #43 merged at `2feefb8` after final head `6877154` passed all 1,110 Linux CI
tests at 94% coverage, both required checks, an OK Sonar quality gate and zero
unresolved findings. Runtime remains `b78be80` / schema 19. Group API acceptance
is blocked by the panel implementation, not replaced with a legacy credential.

The next standalone candidate adds confirmed SQL text editing with explicit
slots, native entities, optimistic content revisions and the shared input/receipt
lifecycle. Candidate schema 21 is not deployed. Focused checks are in progress;
Telegram welcome/menu integration and live acceptance remain pending. See
[sql-text-editing.md](sql-text-editing.md). Overall progress stays at 61%.

SQL text editing passed the initial 59 domain/upgrade/content/customer/WAL cases
and an expanded 27-case edit/catalog-upgrade set. This covers native metadata,
strict template variables, unchanged publication before Save, duplicate and
parallel confirmation, post-write rollback, stale/deleted content, actual source
binding and preservation of newer input. Strict typing passes across 244 source
files. Candidate schema 21, CI/Sonar and Telegram integration remain pending;
runtime and verified progress are unchanged.

The final SQL-text focused set passed all 67 cases after an explicit expected
card-revision guard was added to Begin as well as Save. A stale card cannot
silently adopt a newer published text, and failure preserves prior input. Sonar
feedback was addressed by reading the persisted preview projection through the
same transaction and separating independent test assertions. Full final-head
CI/Sonar are still required; no runtime deployment has occurred.

PR #44 merged at `bf4eab4` after final head `e8306d7` passed all 1,135 Linux CI
tests at 94% coverage, both required checks, an OK Sonar quality gate and zero
unresolved findings. Runtime remains `b78be80` / schema 19.

The welcome UI candidate wires the registered text slot into the actual
administrative home, shared input and contextual navigation. It renders
`{bot_name}` from the verified cached bot identity and distinguishes `/start`
from keyboard-only `/menu`. The initial 35 welcome/prototype/runtime checks and
expanded 57 welcome/catalog/period/group dispatcher checks passed. Native text,
bounded variable expansion, source/page return, configuration-independent
editing, conflicts and lost-preview recovery are covered. Ruff and strict
typing pass across 255 source files. CI/Sonar, direct schema-19 deployment and
live acceptance remain pending; verified progress stays at 61%.

<a id="topic-80"></a>

## Welcome acceptance

PR #45 runtime `77f693d` passed all 1,149 Linux CI tests at 94% coverage, both
required checks, an OK Sonar quality gate and zero unresolved findings before
deployment. A verified online schema-19 snapshot preceded the direct upgrade to 21. Applied migrations 1–21 are now immutable. Existing SQL copy and all old
catalog/period/FAQ/support data were preserved; no earlier fixture was reseeded.
The test panel process and binary were unchanged.

Actual Telegram Desktop actions verified native bold template input, bot-name
substitution, template/result review, confirmation-only publication, original
slot return and the saved receipt. The prompt survived a real restart; the saved
result survived another. Two `/start` commands showed the formatted welcome;
the intervening `/menu` delivered only its short SQL prompt and reply keyboard.
The original welcome/entities were restored with an expected-revision update,
and Back returned to the original text directory. Final checks found no active
input and retained all old data and customer identity. Both restarts had zero
automatic restarts. Production was not accessed.

Full evidence and remaining client limits are in
[sql-text-editing.md](sql-text-editing.md). This adds one support/content/admin
point: verified progress is 62%. Final documentation checks and PR #45 merge are
pending. The full remaining goal, actual panel contract acceptance, publication,
commercial flows, migration and broader client checks remain open.

PR #45 merged at `216e5d5` after final documentation head `3473268` passed all
1,149 Linux CI tests at 94% coverage, both required checks, an OK Sonar quality
gate and zero unresolved findings. Dedicated runtime remains the accepted
`77f693d` / schema 21; all earlier rehearsal checkpoints are finished.

The next contract candidate requires explicit read-operation advertisement so a
group-only panel API cannot imply support for customer subscription reads. The
typed adapter and group use cases reject absent permissions before resource
I/O. The focused panel/group set passed 107 cases, including missing/duplicate
capabilities, explicit permission refresh and revoked group-detail selection.
No installed API or runtime change is claimed. Verified progress stays at 62%.

PR #46 merged at `0cee046` after head `d0e0d2b` passed all 1,163 Linux CI tests
at 94% coverage, both required checks, an OK Sonar quality gate and zero
unresolved findings. Runtime remains the accepted `77f693d` without a panel
connection. Panel contract PR #41 now has the coordinated required
`supported_reads` schema and 13 passing static validation cases.

Panel PR #42 proposes a separate, explicitly enrolled group-only API on top of
that contract. It has independent hashed integration credentials, scoped native
group facts, signed pagination, observed-state revisions and backup/compatibility
coverage. It remains open and is not authorized for an implicit merge or
deployment. Complete customer reads and paid operations still require their
own ownership and atomic operation implementation. This proposal alone does
not increase verified progress.

<a id="topic-81"></a>

## 2026-12-14: durable callback intake candidate

Following merged financial reads and documentation PRs #66–67, the callback
candidate adds authenticated normalized events and versioned independent
reconciliation signals. Equivalent re-delivery requests a fresh read without
duplicating history or money. The component has no HTTP endpoint, worker,
financial application or runtime deployment. Migration 31 appends storage;
existing migrations 1–30 remain unchanged. The initial 160-case set and expanded
225-case native SQL/protocol/failure/upgrade/recovery/read/startup set passed,
with 98% component coverage and 100% decoder/codec coverage. Own CI/Sonar and
complete commercial acceptance remain required. See platega-callback-inbox.md.

<a id="topic-82"></a>

## 2026-12-14: independent provider reconciliation

Callback PR #68 final head `cd770a2` passed 2,022 Linux CI cases at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved findings;
it merged at `fae277b`. No runtime deployment occurred.

The independent reconciler generalizes that same queue for issued references
without callbacks, commits fenced claims before GET and atomically saves money,
provider provenance and progress. Human recovery keeps its own authorization
while sharing frozen-attempt lookup. The initial 82 predecessor, 30 core and
99 composed cases passed, followed by 212 expanded native SQL/HTTP/upgrade/
financial/callback/startup cases at 97% component coverage. Queue, common
financial reads and frozen-attempt lookup reached 100%. Migration 32 is
undeployed; migrations 1–31 remain unchanged. Exact-head full CI/Sonar,
runtime composition and complete commercial acceptance remain required.

<a id="topic-83"></a>

## 2026-12-14: explicit payment runtime candidate

PR #69 final head `7266fe7` passed 2,075 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings. It merged at
`21c6bb0`; the accepted test runtime remains `558a242` / schema 25.

The runtime candidate adds bounded native HTTP intake and sequential scheduled
reconciliation to the prototype only after identity/webhook checks. It is
disabled without payment configuration and uses one credential snapshot. Failed
or cancelled startup closes owned resources; shutdown stops intake before the
worker and client. The callback connection has a shorter SQL waiting budget,
without changing other connections. No migration changed and no deployment or
live provider request occurred.

The 155-case local HTTP, lifecycle, configuration, provider-client and database
set passed at 98% combined runtime/database statement and branch coverage. Native
TCP and SQLite cover admission, timeout, commit failure, writer contention,
credential rotation, partial startup and cancellation. The composed HTTP-to-money
case uses synthetic provider responses. See payment-runtime.md. Own exact-head
CI/Sonar and complete commercial/runtime acceptance remain required; progress
stays at 64%.

<a id="topic-84"></a>

## 2026-12-14: payment runtime delivery and native acceptance

PR #70 final head `1443494` passed all 2,160 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings. It merged at
`cbc0dea`. The dedicated test service runs reviewed application revision
`1443494`, schema 32, with payment configuration absent. Migrations 1–32 are now
applied and immutable.

A new protected online schema-25 snapshot preceded deployment. All 48 earlier
tables and migration checksums survived; configuration was preserved except the
release-specific content path. No default-off HTTP listener opened. The panel
process/binary were unchanged. The installed Linux wheel then passed isolated
HTTP-to-money composition with a duplicate during GET, two completed generations,
two independent reads and exactly one receipt. Hold preservation, owned shutdown
and temporary-data removal were verified. Only synthetic provider responses were
used; the dedicated Telegram identity was checked. Production was untouched.

The private history-cleanup candidate was refreshed against the application
baseline: 269 revisions and 142 refs, protected working trees unchanged,
known-private-value scan and object verification passed. An original bundle and
unpublished publication plan were verified. Remote history, pull refs and caches
have not been purged. Complete financial, panel, UI and migration acceptance
remain open; progress stays at 64%.

<a id="topic-85"></a>

## 2026-12-14: local unsent-order closure candidate

PR #71 final head `d28f53c` passed 2,160 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings before merge
at `51e4706`. It records the existing schema-32 runtime acceptance; no deployment
of the documentation revision was necessary.

The next component adds actor-owned local closure only before a positive order's
provider creation has been claimed. Closure proof and release of its own hold
commit atomically. Requested, unknown, issued, referenced and paid invoices
cannot use it; neither time nor missing hold becomes invented cancellation
evidence. Replay preserves newer holds and immutable history. The shared
financial read includes a separately checked closure fact. Schema 33 is additive
and undeployed; applied migrations 1–32 remain unchanged. No handler or timer
invokes closure yet.

The composed closure/read/checkout/order/upgrade/customer/WAL set passed 150
cases. The final focused set passed 38 after upgrading the predecessor fixture
to include verified money. New closure modules and the shared actor-reference
store reached 100% statement and branch coverage. Native SQL tests exercise
claim races, duplicate/replay, ownership, proof/immutability guards, rollback,
cancellation, stored corruption and interrupted schema-32 upgrade. Exact-head
CI/Sonar and complete commercial acceptance remain pending; progress stays 64%.

<a id="topic-86"></a>

## 2026-12-14: verified closure and late-money candidate

PR #72 final head `290eae7` passed 2,198 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings before merge
at `ddad991`. The accepted runtime remains `1443494` / schema 32, payments off.

The next candidate joins independent provider cancellation with atomic paid
application obligations. Current matched `CANCELED` GET evidence can close an
unpaid order, while a newer callback generation retains the hold. Native proof
checks bind closure to the actual fenced provider read. Late confirmed money
retains the original snapshot, one operation identity and any newer sibling.
Admission checks unresolved immutable history as well as current holds; an
already-authorized create result is preserved after a late payment race.

The composed lifecycle, native proof/admission, upgrade, financial, recovery,
claim-race, checkout, order and local-closure set passed 270 cases. Closure and
paid-obligation modules reached 100% statement and branch coverage. Migration 34
preserves old closures/money and backfills identities without starting application
or closing old provider history; interrupted table replacement rolls back before
retry. Definitions 1–33 are unchanged. No deployment, real provider collection,
panel mutation or production change occurred. Exact-head full CI/Sonar and
commercial/application acceptance remain pending; progress stays at 64%.

<a id="topic-87"></a>

## 2026-12-14: lifecycle delivery and explicit panel ownership candidate

PR #73 final head `664bfe3` passed 2,241 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings before merge
at `39ede66`. The final 109 focused admission, closure and obligation cases also
passed at 100% statement/branch coverage of those modules. Schema 34 remains
undeployed; the accepted runtime is `1443494` / schema 32 with payments off.

Panel PR #43, stacked on open #42, adds explicit local operator enrollment after
confirming the native client and bot owner. Its opaque references, global
client-binding uniqueness, concurrent replay/conflict, exact current grants,
revocation and native deletion/ID-reuse safeguards preserve ownership without
parsing descriptions or editing VPN settings. Native backup carries active,
revoked and retired records and their guards. The first CI run caught the
missing every-table fixture; the corrected fixture is grant-backed and retains
the original assertion. Final head `bc2fbd5` passed all nine checks, including
real SQLite/race/backup/CLI cases, and Sonar with zero findings and an OK gate.
The panel PR remains open and was not merged or deployed. It advertises no new
read or command; complete projections and atomic application are still pending.

The private history-cleanup preparation at the merged PR #73 baseline checked
279 revisions and 147 refs. An additional current-policy scan checked 1,481
historical text blobs with no findings after cleanup; protected current trees
were unchanged. The original bundle and unpublished exact-ref plan were
verified. There was no force push, protection change or support message. Refresh
the frozen refs before any approved publication. Progress remains 64% until
complete commercial, installed-panel, UI and migration acceptance.

<a id="topic-88"></a>

## 2026-12-15: native command boundary and bot protocol adapter

Panel PR #44 final head `549d103` adds owner-filtered subscription reads, stable
native client revisions and explicit URL projection. PR #45 final head `2f3ec3c`
adds per-credential commands, immutable business/attempt decisions and committed
effects, durable postcommit work, restriction review, owner-scoped recovery and
native backup integrity. Each passed all nine exact-head checks and Sonar with
zero findings and an OK gate. Both remain open, unmerged and undeployed.

Actual native reset tests found the slice-upsert conflict with binding guards.
Bulk edit and periodic reset now update existing identities explicitly; missing
rows cannot trigger insertion, partial batches roll back, and direct REPLACE
remains rejected. Local-core delivery, periodic/global resets, unknown access
values, complete remote credential evidence, concurrent renewals, lost replies
and postcommit failure recovery passed in the final native suite.

The bot protocol candidate separates immutable business terms from execution
attempts, preserves native canonical bytes and exact integers, performs one-send
command requests, and verifies owner/order/attempt/hash correlation. Eight
invented vectors matched the actual Go coordinator byte for byte. The initial
110 composed local command/read cases passed; final full CI/Sonar remain required.
No migration, runtime change, real payment or panel command was enabled.
Durable application and complete commercial acceptance remain pending, so
overall verified progress stays at 64%. See [panel commands](panel-commands.md).

<a id="topic-89"></a>

## 2026-12-15: unchanged-panel architecture reassessment

The user required preserving the copied native panel database without bot
tables, fields, indexes, views, triggers, client rewrites or mandatory enrollment.
Source review of the actual stacked PR heads #41–#45 found that the proposal
violates this boundary. It adds 13 tables and related startup, backup, revision,
access-control and worker behavior. Existing native client APIs already expose
many of the required actions. The full disposition and source evidence are in
[panel-api-reassessment.md](panel-api-reassessment.md).

Current TGID ownership and historical bot origin are distinct. Existing bot
history can supply per-subscription provenance through automatic import without
registering clients in the panel. Panel-only data cannot universally distinguish
indistinguishable manually copied origin metadata. This limit and cross-store
exactly-once/concurrency limits are explicit; no schema or behavior exception is
adopted to hide them.

The current contract, migration requirements and repository rules now prohibit
the rejected architecture. The original contract is retained under docs/history.
The stacked panel PRs remain open, unmerged and undeployed; their remote state
was not changed. Dependent bot draft #76 and its local reviewed-attempt work are
stopped. No implementation or production changes were made for this review.

No tests, native startup or actual-copy rehearsal were run in this
architecture-only step. Earlier check results remain historical component
evidence. The progress calculation withdraws two architecture and two contract
points: current verified progress is 60%. Next acceptance is the native adapter,
private source-provenance inventory and unchanged-schema copy rehearsal, not
continuation of the old enrollment stack.

<a id="topic-90"></a>

## 2026-12-15: clarified membership and native read replacement

The user's later instruction accepts manually created clients when their current
TGID and commercial desc markers match the bot convention. Creation provenance
and old payment/trial evidence are not membership requirements. Empty or unmatched
descriptions are excluded. Old trial accesses and issuance history do not enter
the new trial system; migration deletes no panel clients. This supersedes the
earlier source-provenance investigation, not the unchanged-schema requirement.

The candidate reads existing native clients, exact full cards and group names
through normal authenticated GET routes. Shared bounded HTTPS transport avoids
copying connection/error handling. Native envelope and field validation retain
the list/detail distinction, exact identity and counter semantics; unused raw
credentials are discarded. The current-owner use case re-reads desc on detail
instead of trusting an old list or Telegram card. It requires no registration,
panel schema or payment store.

The first 145 native/marker/direct transport cases and subsequent 17 current-owner
cases passed locally. Strict mypy passed ten source files and changed Ruff checks
passed. Full regression is assigned to existing GitHub Actions on the final PR
head; it is not duplicated locally. All examples are invented. The root runtime,
catalog consumers and complete UI are not switched by this increment. Panel and
production remain unchanged. Current verified progress stays at 60% pending
complete native/runtime/commercial acceptance.

<a id="topic-91"></a>

## 2026-12-15: accepted native read boundary and group observations

Bot PR #77 final head `193b1d3` passed the 2,409-case Linux Actions suite at 95%
coverage, both required checks, zero unresolved Sonar findings and an OK gate.
It merged as `a08f6f6`. No duplicate full local suite or deployment occurred.

The next native group observation uses existing group, node and IP settings
GET routes. It keeps exact group names, configured membership, explicit zero,
default inheritance and disabled-enforcement presentation. A content hash
compares observations without inventing a native epoch or cross-request atomic
snapshot. Narrow projections discard unused sensitive bundle fields. Both
parallel reads are awaited on failure. The initial focused 87 cases and changed
mypy/Ruff checks passed. Catalog storage/runtime/UI replacement remains pending;
no schema or behavior changes were made to the panel. Progress remains 60%.

<a id="topic-92"></a>

## 2026-12-15: compatible native purchased targets

Snapshot v2 records exact native group/client observations and a local panel
configuration key without inventing panel revisions or integration IDs. Common
purchased terms, strict charges, request replay and indexed/hash checks remain
shared with historical v1. The ledger reads both formats without rewriting v1
or changing the SQL schema. Primitive values are validated before JSON encoding
can coerce an invalid copied boolean into an integer identity.

The final focused native-snapshot/order set passed 52 cases, with changed
mypy/Ruff checks passing. Provider-evidence regressions passed in the preceding
composed run. Accepted-source comparison confirmed the three v1 canonical
snapshots/hashes and all 34 frozen migration checksums unchanged. Runtime,
catalog selection and paid application still need the native replacement; this
component does not enable money collection or change panel records. Progress
remains 60%.

<a id="topic-93"></a>

## 2026-12-15: native catalog selection and runtime candidate

Runtime configuration and composition now construct the native API client.
Catalog group selection uses exact native names, observed node/IP facts and a
local configuration key. Local pagination detects a changed group list; Telegram
callbacks remain opaque and bounded. Existing shared form/session/navigation
transactions retain confirmation, cancellation, restart, duplicate-save and
concurrent-failure recovery. Publication uses the same native fact validator.

Bot migration 35 appends selection and form tables. Historical proposed mappings
and reviews remain intact without interpreting an opaque ID as a group name.
Existing panel clients need no registration or rewrite. Snapshot v2 supplies
native purchase targets; v1 bytes and all frozen definitions remain unchanged.
Purchase admission is now an explicit bot application-policy port. It has no
permissive implementation or runtime commercial entry. Only the new trial
lifecycle may supply a retained target; old TEST records/history are not scanned.

The focused binding/publication set passed 43 cases and native directory/Telegram
dispatcher set passed 30. Configuration/resource-ownership and checkout checks
passed. Additional upgrade cases preserve old rows, orders, checksums and rich
content; injected migration failure rolls back before retry. Exact Unicode/long
names and callback limits are exercised through the dispatcher. Full latest-head
Actions/Sonar and installed native conformance remain pending. No panel or
production change occurred; verified progress remains 60%.

<a id="topic-94"></a>

## 2026-12-15: accepted native catalog replacement

PR #78 final head `65f582f` passed all 2,454 Linux Actions cases at 95% coverage,
both required checks and an OK Sonar gate with zero unresolved findings. It
merged as `ff1dec5`. The first full run identified two old migration assertions
that assumed 34 versions; they now compare the complete versions and checksums.
Only those failed cases were rerun locally before Actions checked the new head.
No duplicate full local suite, panel change or bot deployment occurred.

Read-only installed conformance confirms native client list/detail and nodes
GET responses. The configured group/IP routes currently return a redirect
rather than a native JSON result. This remains an installed-version dependency;
the adapter must not follow it or invent successful group facts. No new panel
API or schema change was made to hide that result. Overall progress stays 60%.

<a id="topic-95"></a>

## 2026-12-15: catalog-backed paid subscription read component

Bot migration 36 adds canonical/historical PLAN aliases in the bot SQL catalog.
Canonical aliases accompany new offers atomically; conflicts reject instead of
reclassifying old access. No panel schema or per-client enrollment is involved.
The current-owner native reader is reused after listing, and catalog changes
during the read require a refresh. Manual access participates equally; old TEST
cards/history and unmatched descriptions remain excluded. No customer, payment
or referral fact is manufactured by recognition.

The composed Telegram entry now opens the first real paid card, with in-place
arrows for multiple accesses. It retains the exact selected client across
refresh/restart, rechecks owner markers, preserves full names/native entities
through shared text pagination and rejects obsolete/foreign callbacks. Native
seconds, expiry priority and completed-plus-current lifetime traffic preserve
panel semantics. Shared integer unit formatting is reused by tariff fields.
All new copy uses new SQL keys; existing content and placeholder contracts stay
unchanged. Old prototype subscription entries use the real read path.

Focused marker/current-owner, composed Telegram/value, native upgrade, menu
policy and directly affected period-display checks passed. No full local suite
was run; latest-head Actions/Sonar will provide full regression. Native IP/URL,
commercial actions, new trials and live acceptance remain separate work. The
read-only slice does not claim complete subscription workflow acceptance.
No deployment occurred. The historical estimate is withdrawn; use the fixed function register.

<a id="topic-96"></a>

## 2026-12-15: native integration disposition and acceptance accounting

The revised goal retires weighted progress percentages in favor of the fixed
function register and complete live-scenario acceptance. Existing foundation
work is reused; green component checks alone do not complete a function.

Panel main `1104c59` and each rejected PR head were rechecked. Panel PRs #41–#45
and dependent bot PR #76 were closed without merge, with explicit explanations
and links to native read replacements and the current contract. No formal new
panel PR is created: the currently identified operations already have native
API exposure. Future demonstrated gaps require minimal existing-service API
wrappers. No panel code/schema, native behavior or running service changed.
Architecture-only review and PR disposition ran no tests.

Bot PR #79 final head `69102e9` passed 2,517 Linux CI cases at 95% coverage,
both required checks and an OK Sonar gate with zero unresolved findings before
merge `13cffa3`. It remains undeployed. The next acceptance is unchanged-panel
migration and real marker-based access reads, not continuation of the rejected
storage/command architecture. The function register records remaining work.


<a id="topic-97"></a>

## 2026-12-16: assembled reminders accepted; broadcasts connected

The assembled reminder revision `de663c6` passed both required checks, full
Actions and strict Sonar with zero unresolved findings. One combined dedicated
Telegram/stand rehearsal accepted the administrative and paid-delivery boundary,
including native formatting, restart, duplicate prevention, unavailable native
reads and recovery. Original bot/profile/native facts were preserved. Applied
bot migrations 1–44 are immutable; full F28 still requires its documented
commercial, new-trial and legacy-cutover dependencies.

The next agreed functional block connects administrative broadcasts. Four
populations share current access observations and the existing customer registry.
Pending bot migrations 45–46 add messaging availability facts and draft/recipient
receipts only. Native text/photo previews, URL-button editing, expected revisions,
audience revalidation, atomic confirmation, shared delivery recovery and factual
results use existing services. No panel write, schema or API is introduced.
Focused changed/direct cases passed; assembled-head full CI/Sonar and combined
actual acceptance remain pending. A separate nonadministrator test account is
required for real successful delivery because administrators are excluded.


<a id="topic-98"></a>

## 2026-12-16: broadcast follow-up accepted; Telegram proxy block connected

Broadcast revision `9c130f3` passed full Actions and strict Sonar with zero
unresolved issues. Its code-only test update preserved schema 46 and all original
configuration/content/native state. Actual Telegram retained one content preview
across audience changes/refresh, generated a new verified preview for changed
URL buttons and restored the source menu after cancellation. Real successful
nonadministrator text/photo delivery still requires the pending second test actor.

The next assembled block connects the Telegram proxy catalog through shared
input/forms, native URL buttons, SQL copy and current subscription observations.
Its one global switch is the existing menu flag. Confirmed edits retain numeric
IDs, order and exact URLs; stale reviews cannot overwrite another administrator.
Public entries remain available when private-right observations fail. There is
no server management or panel write. Additive bot migration 47 preserves applied
1–46. Focused composed, shared-policy and direct-upgrade checks passed; full
latest-head CI/Sonar and combined actual acceptance remain outstanding. F29 is
Connected, not live-accepted. Legacy catalog import remains part of F32.

<a id="topic-99"></a>

## 2026-12-17: independent business-monitoring data component

The agreed monitoring scope was checked against its functional and final visual
definition. It is one business card with four periods, without technical
subsystem dashboards. A separate branch from the checked proxy candidate adds
calendar windows, explicit source coverage, idempotent entry observations and
one-snapshot user/verified-money reads. It reuses the known-user registry and
messaging predicate; no second registry, panel operation or financial writer was
introduced. The observation schema remains unregistered.

Twenty targeted cases passed: calendar/DST boundaries, user/admin/availability
semantics, event replay/reopen, unknown/future coverage, source failure, actual
verified receipts, fee/rounding separation, receipt date and inconsistent restored
evidence. The initial monetary fixture lacked its imported dependency and complete
rounding provenance; these fixture errors were corrected without weakening payment
verification, and only the affected cases rerun. Source mypy and Ruff passed.

No route hooks, new card, migration, stand activation, PR or full component-only
CI was performed. Trial reservation time is not issuance time. Executed-order and
refund metrics require their authoritative business sources; no zero or invented
execution/refund record fills that gap. F31 remains incomplete and Not started in
this candidate's application register.

<a id="topic-100"></a>

## 2026-12-17: business-monitoring candidate assembled

The first administrative entry now opens one SQL-backed business card. Calendar
period changes, refresh and return reuse the existing durable message navigation.
Shared matched-handler observations count admitted start/menu, FAQ, support and
trial entries after permission guards. Prototype commercial/profile callbacks
remain untracked. Missing sources render unavailable, independently of exact
zero counts in connected sources. Native entities and edited content survive
seeding and navigation reconstruction.

Additive bot migration 48 registers the observation schema and a nullable trial
confirmation timestamp. The existing successful trial result stores its time in
the same transaction; an unresolved attempt retains uncertainty and old issued
grants retain unknown dates. The direct 47-to-48 case preserves earlier migration
checksums and original grant values. No panel schema or behavior changes occur.

Focused composed, authorization, failure, confirmation-date and upgrade checks
passed, along with changed-source type/lint/format and repository-data checks.
The assembled candidate still needs full latest-head Actions/Sonar and one
combined actual Telegram/stand rehearsal. Commercial application/refund and
unimplemented entry sources remain explicit dependencies. F31 advances to
Connected, not Verified. The independent F30 implementation remains separate;
its code is not silently included in this branch. Production is unchanged.

<a id="topic-101"></a>

## 2026-12-17: publication follow-on read component

While the assembled monitoring head runs its full Actions checks, the next
catalog block proceeds on a separate branch. The current directory/header are
explicitly draft-only; attaching publication without another read path would
make the saved offer disappear from administration. Bounded all-state reads now
retain published and hidden offers, their state and stable pagination. Existing
draft-only contracts and write restrictions are unchanged.

Eight changed/direct cases passed, including actual visibility-service publish
and hide transitions, mixed-state tied-position traversal, missing entries and
page bounds. Changed-source Ruff/format/mypy passed. No helper-only full CI,
runtime activation or new live rehearsal was performed. F12 remains Code
implemented until its complete administrative scenario is connected; real
native group conformance and accepted publishing remain outstanding.

<a id="topic-102"></a>

## 2026-12-17: reviewed native catalog visibility connected

The independent catalog block connects publication and withdrawal reviews using
the existing visibility service and durable navigation. Current group facts,
offer revision and mapping are checked again at confirmation. An unavailable
native read cannot publish; withdrawal remains a bot-only action and works
without native availability. Cancel/close do not mutate sale state. SQL-backed
state-aware cards keep published and hidden offers and their periods reachable.

Eight composed cases cover confirm/cancel, stale replay, restart, changed group,
concurrent metadata, another actor, native failure before/after review, last
period withdrawal and closed controls. Twenty-nine directly affected previous UI
cases also passed. Strict nested native facts use JSON decoding after persisted
navigation reconstruction; validation was not weakened. Earlier read components
passed eight catalog and six period cases. Changed-source static checks passed.

F12 is Connected, not accepted on the stand. Non-draft mutation/usage guards and
installed native group conformance remain outstanding. There is no panel write,
new schema, helper-only full CI or live activation. The assembled candidate still
requires full Actions/Sonar and one combined actual acceptance.

<a id="topic-103"></a>

## 2026-12-17: monitoring report accepted on Telegram Desktop

PR #94 revision `7bbf0c7` passed 3,129 Actions tests at 94% coverage, both required
checks and strict Sonar with zero unresolved issues. Its isolated bot migration 48
preserved 79 predecessor tables, their previous profile and the native client
records/schema. The real Telegram admin report accepted all four periods, refresh,
saved period after a service restart and return to the original menu in the same
message. The test service reported zero automatic restarts.

F31 remains Connected. The live rehearsal covered administrator navigation and
rendering. Ordinary-customer observations, genuine trial completion, unavailable
sources and remaining business projections retain their outstanding status.

<a id="topic-104"></a>

## 2026-12-17: published and hidden tariffs can be edited

The existing administrative forms now edit metadata and periods in every sale
state. The saved group and enabled/total periods appear in the catalog. A failed
attempt to disable the last available period rolls back the offer revision and
keeps the staged form available. Adding an enabled period allows the former one
to be disabled while preserving its key and terms. Group binding changes stay
limited to drafts while the existing-client reassignment contract is open.

The directly affected form, draft repository and binding set passed 89 cases.
An additional 12 cases passed after the catalog projection changed, including
the saved group, enabled-period count and contextual returns. Targeted type,
format and lint checks passed. At that stage, ordering, unused-record removal and
combined acceptance were still open.

<a id="topic-105"></a>

## 2026-12-17: catalog order and checked removal connected

The offer and period cards move a record through its reviewed neighbor. A stale
neighbor, offer revision or callback cannot move a different record. Tied legacy
positions use stable key order and are normalized when moving through a tie.
Thirteen changed and direct query cases passed.

Physical removal checks retained orders and trials, historical alias references,
current native access and the last enabled renewal period. Confirmation repeats
the native observation. Local checks and deletion run together, including when
an order is created during the native read. The panel retains its normal schema
and operations. Nine distinct composed removal cases passed, including cancel,
restart, replay and unavailable native usage. The native observation cannot fence
a concurrent manual operation in the panel.

Customer preview, renewal-window settings, installed group conformance and full
stand acceptance remain open. The function register stays at Connected.

<a id="topic-106"></a>

## 2026-12-16: combined proxy boundary accepted; external input started

Proxy revision `f417eba` passed both required checks, 3,098 Linux CI cases at 94%
coverage and strict Sonar with zero unresolved issues. Its isolated bot 46-to-47
activation preserved 76 previous tables/data, the old profile and native state.
Combined actual Telegram/stand evidence covers confirmed metadata administration,
paid/public projection, shared switch, both pagination paths, real restart,
unavailable native reads and recovery, cancellation and contextual returns.
Original settings were restored and synthetic fixtures removed. Genuine new-trial
rights and final confirmed deletion through Telegram remain unaccepted; F29 stays
Connected. Applied bot migrations 1–47 are immutable. Production is unchanged.

The next agreed block begins external-source validation without network requests,
storage migration or native mutation. UTF-8/BOM/Base64 and supported VPN/proxy
keys retain exact source ownership boundaries, complete-input rejection, order,
deduplication and existing feed URL policy. Current native list/detail reads were
verified, but normal full-card save has a traffic/manual-link preservation gap.
Its narrow-write API disposition is pending before synchronization. Eighty-three
focused input cases and two added normalization/policy cases passed; changed
source mypy/Ruff passed. No full component-only CI or live deployment was run.
F30 remains Not started until the actual catalog/application is assembled.

The independent source-catalog component adds typed delivery/origin/assignment
values, stable IDs, tombstones, one transaction revision and atomic capacity
checks. Its schema is deliberately unregistered until the block is assembled.
Eleven real-SQLite/model cases and one additional UTF-8 capacity case passed;
changed-source mypy/Ruff passed. No source was fetched, no native client changed,
and the dedicated bot still runs checked proxy revision `f417eba` at schema 47.

<a id="topic-107"></a>

## 2026-12-17: external-source download, last-good check and ownership components

The source downloader uses the existing locked aiohttp dependency with verified
TLS, validated/pinned resolver answers, redirects disabled, environment proxies
disabled and an eighteen-second deadline. Wire and decompressed gzip/DEFLATE
sizes are bounded independently. Generic failures redact source material and
cancellation remains cancellation. Twenty-five focused transport cases passed.

Last-good check publication occurs outside network calls and under a source
revision fence. Failure/capacity rejection retains prior content; edits, deletion
and a newer check defeat a delayed response. Fifteen check/cache cases passed.
Seventeen pure projection cases verify type-aware assignment deduplication,
exact-marker ownership and preservation of manual/local/future link maps. Changed
source mypy and Ruff passed. This is component evidence, not actual functional
acceptance. The pending source schema is still unregistered; no UI, worker,
native write, full component-only CI or deployment was introduced. F30 remains
Not started until assembly. Native links-write guarantees remain pending.

Targeted native source inspection also confirmed the existing read-only
`subConvert` capability and its fetching limits. It allows native local/redirect
fetching; bot checks must not be presented as a guarantee of later panel fetches
or of loopback equivalence across separate hosts.

The existing converter was subsequently verified through one read-only actual
test-stand call using an ephemeral local synthetic feed. It returned one outbound
and left the native service/binary unchanged; the feed was closed. The adapter now
uses the native form operation and discards returned keys. Native-sub checks use
that adapter instead of a bot-host loopback fetch. Fourteen native adapter cases
and three directly affected native-check cases passed. No panel code changed.

Shared source preparation accepts text/TXT/BOM/Base64 keys, expands a URL only
in External Link delivery and preserves one URL after native-sub validation.
Prepared creation/replacement commits content with its successful observation in
one bot transaction. A replacement keeps its stable identity, switch and audience.
Fourteen preparation cases and fourteen directly affected non-native check cases
passed; source mypy/Ruff passed. These are internal assembly components, not
another runtime deployment.

The confirmed source editor now reuses the shared input coordinator and form
receipts. Delivery/name/payload and assignment phases survive reconstruction;
duplicate save, stale input, cancellation, ownership and permission checks retain
the previous catalog. Sixteen focused form cases passed. SQL-backed list/detail,
assignment pages and preview cards retain exact native keys outside the UI.
Thirteen impact/card cases passed, including unavailable-read confirmation guards,
native entity preservation and the shared proxy pagination contract. Three initial
test-fixture mismatches were corrected and only those failed cases rerun.
The source schema and UI are not registered or activated yet; controller wiring,
bounded Telegram document transport, scheduled checks and native application are
still incomplete. No whole-function completion or live acceptance is claimed.

Source controllers and their composition factory now connect the internal form
and browsing paths, including the sales return, rename/cancel/remove and native
URL checks. Three composed tests passed with actual bot SQLite and synthetic
Telegram/native HTTP transports. They do not exercise the root runtime or count
as actual user acceptance. The shared navigation policy can acknowledge declared
long checks before HTTP work; default behavior and authorization stay intact.
Population-dependent previews also acknowledge early and publish a refreshable
progress card before reading the panel. This path was exercised through native
rich-message plans, not an assumed plain-text fallback.
The changed navigation and new bounded TXT transport module passed 22 directly
affected cases. Actual file bytes are limited even when metadata understates
their size; deadlines and cancellation are covered.

Six refresh cases passed: four-item sequential batches, only enabled expanded
URLs, exact persisted fifteen-minute boundary, failure backoff with last-good
retention, changed-revision skip and cancellation. The composition exposes this
operation but does not schedule it yet. Source mypy/Ruff passed. No panel write,
panel PR/deployment, migration 48, root activation or full component-only CI was
performed. Native application still depends on the pending API guarantee decision.
F30 advances to Code implemented under the existing register definition: relevant
administrative/application code now exists, while root connection and complete
functional acceptance remain outstanding. The fixed candidate counts are 12
Verified, 8 Connected, 6 Code implemented and 6 Not started.

<a id="topic-108"></a>

## Integrated cloud candidate

See [cloud acceptance](cloud-acceptance.md) for exact revisions, build,
migration order and remaining live checks. Combined external input and due
refresh with Sales. Reconciled native link actions with current paid and
trial reads and the IP display. Tested upgrade 48 → 49 → latest separately
from checkout type checking. No historical verification status is extended.

<a id="topic-109"></a>

## Customer and staff commerce

The integrated candidate activates accepted private referral links, profile
and payment history through current actor registration. The staff order
directory can open the same profile used by support and the user directory.
Both staff commands require administrator status at the bound confirmation.
Sales exposes referral policy. The read-only history does not create money,
and hiding profile entry does not invalidate already-authorized obligations.
See purchase-checkout.md and paid-order-lifecycle.md for financial boundaries.

<a id="topic-110"></a>

## Existing paid card lifecycle

See [existing access](existing-access.md) for admission, application, replay,
native preservation limits and verification. The configured runtime uses
the existing renewal/change switches. All zero-cost confirmations require
an explicit decision. No business service uses direct panel storage.

- Catalog operations, migration 55. Reviewed marker-scoped moves, inherited
  trial edits and a read-only retention report. Five local native scenarios
  passed, including three moved clients. Focused trial, catalog and navigation
  checks passed (46). Keep real Telegram and concurrency acceptance open.

- Added observed purchase/renewal/change activity and execution statistics,
  cumulative refund reconciliation, referral reversals and private staff alerts.
  Local provider transport is synthetic. The 47 to 48 migration test checks
  historical rows before advancing to the current schema to use new readers.

- Added staff payment filters and scoped profiles, shared one-shot search,
  full event/history pages, recovery of a lost creation result, persistent
  recheck requests and staff closure evidence (57). Preserved provider and
  manual settlement separation. Python quality and Sonar checks passed on
  the commerce and existing-access candidates.

- Added a normalized business-v1 offline rehearsal, exclusive staging,
  cross-record checks, immutable evidence, restart and runtime exclusion (58).
  Six real local native scenarios and nineteen focused import tests passed.
  Legacy data extraction and working historical projections remain open.

- Linked commercial reminder actions to the shared catalog and renewal
  review. The reminder, subscription and lifecycle regression slice passed
  locally (56 cases). Telegram delivery remains a separate acceptance step.

- Grouped the interface controls with welcome and reminder shortcuts.
  Added ordered subscription instructions, reviewed route bindings and
  contextual returns (59). Local transport and SQL checks passed for 208
  affected navigation tests and 100 FAQ/card tests including stale visibility.
- Restricted the rehearsal command to the fixed candidate name inside the
  operator's working directory. Rejected traversal, alternate names, hard
  links and journal sidecars. Split the validation of payment evidence,
  history and notice generations. The 47-case migration, reminder and local
  panel slice passed. The operations base passed both required checks.

- Added fifteen grouped section templates, mandatory placeholders, preview
  examples and explicit confirmation in the shared SQL editor. All 69
  affected editor, reminder, account and card tests passed locally.

- Shared staff profile now includes native page observations, invitation
  evidence and a pinned direct-message draft. Customer invitation history
  paginates without a thirty-row cutoff. Corrected zero-page return state and
  long Unicode reason layout. Rechecked 71 affected cases after correction.

- Added explicit public service startup with a separate dedicated testing
  policy, private files, checked native reads, same-host ownership and
  packaged resources. Removed demo fallthrough from composed routers.
  Corrected fixed keyboard pairs and commercial copy. The affected 166
  tests passed, including seven local native cases, a two-start service
  exercise with a fake Telegram session and zero remaining tasks. Verified
  offline noneditable install, CLI and wheel with seed and 59 migrations.

- Added evidence-limited service correction after independently verified
  full returns (60). Rechecked 120 targeted cases including preserved
  manual-client renewal and inverse on a local native server, unbound groups,
  changed owners, partial evidence and restart following a committed edit.

### F06 document slots

Connected two independently editable document URLs and customer buttons without
rewriting the optional custom list. The affected editor and browser slice passed
125 cases. Previous live observations do not cover the new buttons.

### F30 and F32 native inspection

Added an opt-in reduced links projection and closed candidate comparison.
294 local cases passed plus eight scenarios against the disposable panel.
A real bulk edit retained the old manual link and discarded the supplied
replacement. The supported runtime performs no native source writes.

### Native change conformance

The isolated build returned known IP policy with observation disabled.
All 13 opt-in scenarios passed, including five change cases for equal, higher
and lower rates, expired and perpetual access. Replayed confirmation and two
worker passes preserved identity, manual links and subscription endpoints.
Actual agent traffic and enabled IP observation remain separate checks.

### F32 preflight consistency

Validated the ordered FAQ instruction selection, editable nonempty templates,
source evidence dates and qualification authority. Staged reporting separates
applications from collected money. The migration and interface slice passed
50 cases, including rejected inputs and exact restart replay.

### Production package inventory

Moved the example card implementations, callbacks, fake order, sample URL and
demo copy from the service package into tests/support. The shared welcome and
menu path remains under the historical prototype package. Old customer buttons
are still handled by the real feature guards. 152 affected tests passed.

### F30 resolver review

Added separate exact approvals for the panel resolver and for bot-local
downloads. Kept public HTTPS expansion on the bounded DNS/TLS transport.
The assembled slice passed 290 cases, including all 14 native scenarios.
The real converter read the approved disposable feed once, retained no
expanded keys in the bot and left the native client inventory unchanged.
An altered query failed before a resolver call. Updated new-install copy
to distinguish a saved assignment from client link delivery.

### Retire the rejected panel path

Moved the rejected settings, projections, client and command codecs to test
fixtures. All original contract cases remain in the suite. The application
keeps only the stable local key type, native adapter, redacted errors and
transport. Immutable snapshot readers and migration checksums are unchanged.
537 affected cases passed. No panel files were modified.

### Assembled review checkpoint

Pinned the combined application tree at 3d5536807dcc. A clean local wheel
import confirmed 1,128 copy records, 60 migrations and no demo or rejected
panel client. Ruff, strict typing and the data guard passed. All 14 native
cases passed. The volume cases cover concurrent writes, 10,000 synthetic
cards, queued broadcasts, two reminder stages and worker reconstruction.
See [candidate audit](final-audit.md) for proof boundaries, native methods
and the ordered external acceptance run. Review the current head checks on
GitHub before any approval. This record grants no release or merge authority.

### Review follow-up

Rechecked the full entry-event inventory. Valid published guide openings
now count as connection events. Withdrawn shortcuts do not count. Simplified
the shared financial details, migration and inspection handlers. The two
targeted slices passed 222 and 71 cases respectively. Parallel standalone
fixtures using one invented identity correctly conflicted under the intake
guard. The harness now assigns separate synthetic identities per process and
still tests the same-identity exclusion. All 14 native cases and 11 service
cases passed together on 4fb277e610b5. The optional Linux observation is
documented in cloud-acceptance.md. Corrected older module status text and
retained earlier results in the history. Review the final PR head on GitHub.

### Delivery and release verification

A six-minute observation exposed a synthetic sequence error. The second
startup used an older Telegram update number after the request loop. The
receiver rejected the obsolete update. The corrected harness uses strictly
increasing update numbers across both lifetimes. Its first successful run
completed 84 and 83 requests, with clean task shutdown and SQLite checks.
This is a local process observation with a real panel and simulated Telegram.

Earlier Sonar annotations on the stacked work led to smaller handlers,
explicit ASCII-only parsing, isolated failure assertions and simpler native
maintenance checks. A full refund before delivery now suppresses an already
prepared access message, including after reconstruction of the worker.
Alerts revalidate the adjustment and its destination. Targeted review slices
passed 701 and 373 tests. The checkpoint at e75f084f3fad passed strict typing,
lint, formatting, the data guard, 14 opt-in native cases and 11 service tests.
The installed wheel passed its dependency check, resource import and both
stand/upgrade.py scenarios. See [the audit](final-audit.md) for boundaries.
The latest GitHub head is the required CI and Sonar reference for review.

### Review of the assembled maintenance and staff paths

Separated inheritance enqueue, destination readiness and staff-only screen
selection. Review revision 5f0353b01791. The 59-case affected run included
all native and service tests, group transfers, staff actions, commercial
flows and corrections. Both cross-version rehearsals passed with the
rebuilt wheel. The previous six-minute run at e75f084f3fad handled 83
and 84 requests with clean shutdown. Check the exact current PR head for
full regression results and analysis.

### Profile query and navigation review

At 562c07a075a9, the ordinary profile uses counts and policy only. A
paginated query for invitation identities runs only on the referral page.
A dispatcher regression checks both transitions. Split FAQ writes from
route selection and kept explicit screen authorization on return. During
this review 88 cases passed across profiles, instructions, SQL text,
subscriptions, startup and native contracts. After consolidating profile
route selection, the 32-case profile, service and native run passed again.
The rebuilt installed package passed dependency checks and both upgrade
scenarios. See final-audit.md for the current code revision and wheel hash.

### Cumulative review after #104

At efee11b26e12 a fully refunded unissued receipt kept a customer blocked.
Checkout also offered conversion past retention. Reproduced both in focused
tests. Commit 4b92e558b938 adds bot migration 61, a durable pre-claim refund
outcome and common admission, readback and history rules. An already claimed
send stays subject to native reconciliation. The local 213-case slice covered
automatic and manual paths, partial and disputed payments, callback replay,
newer holds, restart and competing claim orderings. Populated v60 backfill
was checked without changing any published migration.

Commit 425f11a59c7c freezes the reviewed purchase path. A separate purchase
may encounter a matching unchanged expired trial. No cleanup is required.
The 83-case combined run passed, including 16 opt-in tests against a local
native API, a late conversion payment, exact time boundaries, policy changes
and card identity drift. Both installed-package upgrade rehearsals passed.
These slices overlap. See final-audit.md for package and evidence boundaries.
Use the cumulative PR versus main for final CI and analysis. Earlier PR
results describe their individual comparisons only.

The first analysis of #105 against main reported five findings at
9cb95e944c6f. At 4ffd1b27c3f9, registration of information and commercial
actions, remaining-time pricing and the access preview have separate
functions. Removed a redundant CLI return and separated two independent
source assertions. No analysis settings changed. The 193-case focused
suite, installed wheel checks and both repeated v50 upgrades passed.
The PR tracks the CI and Sonar results for the latest head.

<a id="topic-111"></a>

## PR 105 static-review corrections

Commits b4a631f503f6 and 8ecd75e2a2d0 implement C01–C09 from the subsequent
F01–F32 review. Bot migration 62 adds durable expiry outcomes, invoice
dismissals, trial pruning fences, original-grant creation evidence, reminder
archives and the explicit import activation record. Existing migrations retain
their checksums. Historical payments, events and monetary projections are
visible through the ordinary directory and shared profile.

The legacy import adapter reads a detached source and a reviewed settings map.
It preserves FAQ hierarchy, native Telegram entities and ordered albums.
Financial overrides must retain source ownership, amount and transaction.
Unresolved imported obligations block activation until source reconciliation.

Panel PR #47 exposes only a conditional wrapper around the existing client
save transaction. The bot's opt-in adapter uses it for current-state checks,
source links and trial cleanup. It adds no panel database objects, subscription
registry, reset policy or background worker. Neither repository has been merged
or deployed as part of this follow-up.

See pr105-corrections.md for the decision rules and validation boundary.
Latest-head Actions and Sonar results belong to the PR. Actual Telegram,
merchant, installed-panel and visual acceptance remain deferred.

<a id="topic-112"></a>

## Console privacy during startup and polling

The prototype and maintenance commands now share the restricted service log
formatter. The console boundary handles malformed options, configuration
failures, nested API exceptions and cancellation without printing supplied
values or tracebacks. The service retains its existing public failure message.
Synthetic tests exercise all three entry points, including a failed background
task. These checks cover local error handling and make no Telegram requests.

<a id="topic-113"></a>

## Native identity of issued trials

Grant reads join the original panel creation timestamp recorded in migration 62. An absent stamp or a replacement reusing the same ID, name and description
cannot confer trial rights or authorize conversion, group inheritance, source
reconciliation or completion. The upgrade retains historical issuance facts.
First issuance requires consistent positive timestamps in both native reads.
See [new trials](new-trials.md) for the read and recovery rules.

<a id="topic-114"></a>

## Native save and post-commit refresh

An ordinary save may commit before its response data is assembled. Older
failure envelopes and incomplete responses now retain an unknown outcome.
A refresh-required success acknowledges the write and still needs exact
readback. Tests cover both adapter configurations, missing commits, held
orders, recovery without resending and conditional rejection handling.

<a id="topic-115"></a>

## Reminder recipients on startup

The public and private dispatchers check registry membership and the latest
messaging availability before admitting or sending an expiry reminder.
A manual panel owner alone receives no automatic notice. Imported customers
retain eligibility under the same evidence and role checks. This change
leaves commercial ownership, direct numeric messages and explicitly selected
broadcast audiences unchanged.

<a id="topic-116"></a>

## Payment register recovery

The staff action and its callback require a verified payment receipt before
recovery. Regressions cover a manually authorized purchase, a free change,
a verified paid change and completion. Background processing still honors
the original service authorizations. No schema or payment state changed.

### Repeated cumulative refund observations

A verified total can recur after an incomplete read. Migration 68 retains
each change of assessment in an append-only relation to its matched read
and existing booking. Equal observations have no second accounting or
notification effect. The settlement tests alternate missing, regressive
and repeated totals with and without a dispute and check the history filter,
balance and exact application count.

<a id="topic-117"></a>

## Acceptance follow-up for support and subscription displays

A bounded history could show the latest ticket status without the latest
answer. The repository now checks the actor-visible upper boundary within
the page snapshot. The presentation distinguishes later messages, inaccessible
media, directory returns and ticket closure. The unit renderer preserves
numeric contracts in custom templates. Duration formatting has no effect on
billing, reminder schedules or entitlement decisions.

Regression cases cover private notes on a bounded page, missing media, directory
return after reconstruction, mixed scales, custom fixed units, resets and
time boundaries. These are dispatcher and storage checks. Mobile and desktop
acceptance remains separate.

<a id="topic-118"></a>

## Native source preview after concurrent edits

Keeping the same offer and client count could hide a reassignment, disabling,
expiry or a manual link edit during inspection. Counter traffic could also
cause a false failure. A shared card comparison and a second detail observation
now reject relevant drift. Regression tests exercise ownership, native identity,
group, expiry, enable state, manual rows and counter changes. The native
migration rehearsal in both API modes checks the read-only contract.

### Final inventory during isolated inspection

A candidate identified by client and tariff could survive a change visible
only on the last list read. The outer aggregate check could miss the same
change. The read-only projection and both outer audits now check one inventory
throughout the inspection. Regression cases change ownership, status, quota
and other identifying data after the second detail, then verify the final
list and outer check with real SQLite state. Reordering clients and changing
usage counters alone preserve the result. No new fields enter the report.

### Contracted quotas and measured usage

The short usage formatter could make distinct commercial limits look equal.
The shared unit renderer now identifies the contracted field in each template.
Integer rounding preserves the byte-level limit in catalogue, checkout, trial
and subscription views. The input parser, SQL records and charge calculation
are unchanged. Tests cover period creation and editing, close limits through
the purchase dispatcher, original prices, mixed scales and custom suffixes.

### Traffic labels in subscription previews

Static examples hid the difference between automatic unit labels and the
numeric fields used by customized templates. The administrator now sees
the same formatting path for a sample lifetime counter and the independently
rendered traffic line before saving. A SQL notice explains the numeric unit.
The registry is unchanged. The dispatcher test checks the original SQL text
before confirmation and the exact submitted text afterwards.

**Subsequent review · isolated checks only.** [Order handling](existing-access.md) preserves suspensions during free changes and checks usable paid quota. [Migration 69](purchase-checkout.md) requires fulfillment and verified money for new referral credit. [Periods](offers.md) start at one ruble. New [trial selection](new-trials.md) excludes cheaper legacy prices. The separate [offline recovery](operations.md) procedure uses the active version. No earlier acceptance status changes.

**Offline migration rehearsal.** The predecessor check in `tests/stand/upgrade.py` now expects schema 69. The previous expectation of 68 stopped after a successful upgrade. Repeated initialization with an issued trial from 48 and with funded and applied orders from 50 preserved the original business rows, edited and empty texts, and the untouched backup. These synthetic checks do not qualify a live migration.

**SQLite during dispatch.** One authorized message or button action reuses a connection only across sequential calls from the owning task on the same database. Nested checkouts and other tasks open independent connections. Transactions still commit or roll back individually. Dispatcher and background transactions on the same `Database` instance share a FIFO queue. Reads bypass it. A writer that waits longer than `busy_timeout_ms` in the queue gets `TimeoutError` before starting SQL. SQLite applies its own busy timeout to `BEGIN IMMEDIATE` for contention with other instances or processes. Connections close when that action ends, including cancellation.

### Customer navigation and automatic ticket delivery

The interface uses the existing Telegram dispatcher, feature settings and
native panel reads. Subscription arrows preserve the exact client ID. The
connection view keeps the two addresses out of navigation state and offers
an independent copy button for each supported address. The customer profile
shows active access and expandable order, ticket and referral totals.
Opening a support ticket exposes the shared customer profile to staff only.

Ticket pages open with the latest entries on page 1. Unsupported content and
known delivery rejections use the existing automatic fallback. A timeout does
not authorize another send. Dismissing a card leaves the ticket open. Resolving
the ticket requires confirmation. Checkout and order history share a payment
button. The provider and commercial operations are unchanged.

The predecessor resource from `0209456` is part of the stock history.
The isolated upgrade checks cover the original file, preserved custom rows,
deletions, empty text and repeat startup. See [stock upgrades](stock-upgrade.md).
Local dispatcher tests use synthetic requests. Verify actual client rendering,
keyboard layout and copy actions before extending the stand verdict.

Numeric durations use дн., ч., мин. and сек. Prices use ₽. The navigation
model accepts reveal flags from stored subscription cards and omits them on
the next write. Removed copy stays in the SQL inventory for audit purposes.

### Reply keyboard and address copying

Private menu selection cleanup runs after dispatch. The subscription and
invitation views share inline address formatting. The subscription card uses
the same details control as the profile. Tests cover SQL labels, deletion
failures, address boundaries, copy buttons and ordinary fallback. Check
clipboard behavior separately on desktop and mobile clients.

Migration 70 stores private notes only in the bot database by panel key, owner and client ID. The editor rechecks ownership before writing. Card links and native copy buttons share the same fresh client snapshot. Old connection callbacks reopen the card. Opening the details block and copying are local Telegram actions without bot callbacks.

## F14 — subscription import

Deploy a panel supporting `format=import-clash` and `format=import-happ` first. The card derives both URL buttons from the selected owner-checked client without persisting addresses in navigation. HTTP, expired and disabled subscriptions retain manual copy. SQL content supplies the button labels. Device acceptance remains pending.

Each open or refresh reads `subImportFormats` from the same `/load` response as the subscription base. Older panels and absent, empty or malformed capabilities retain manual copy only. Existing Telegram messages change on card refresh.

F14 uses current up and down counters for both the card status and import availability. A positive volume is exhausted at equality. Expiry takes precedence. A disabled client without quotaPaused evidence stays disabled. Rendering does not change the client or order terms.

## Schema 74 and subscription cards

Customer and staff cards share the confirmed quota pause status. Fetch observations are validated separately from access. Format selection controls panel requests, availability notices and copy or import buttons. [Loopback panel checks](cloud-acceptance.md) run in CI.

## Customer subscription labels

Cards, profiles, trial conversion, renewal, plan changes and reminders now share
one display formatter. Offline tests exercise two matching labels with distinct
copy and import URLs, private notes, formatted Unicode text and full order
targets. No schema or configuration change is required.

## WARP assignment on access changes

Schema 75 adds panel-scoped policies and verified assignment receipts to the bot.
The existing administrator editor handles per-offer and trial selections and
separate batch confirmation. Offline tests cover checkout, issuance, conversion,
renewal, plan change, correction, stale edits, and upgrading from schema 74.
No live profile was changed during development.

## Administrative support directory

The staff directory lists each ticket once as a button. The customer history
keeps dated subject previews. Screen and dispatcher tests cover pagination,
subject search, opening a ticket and returning to the same list. This change
requires no schema or content migration.
