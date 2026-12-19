# Superseded status before runtime assembly

[English](status-before-release.md) | [Русский](status-before-release.ru.md)

<!-- navigation -->
[Overview](../../README.md) · [All guides](../index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Current stage](#topic-1)
1. [Verified runtime](#topic-2)
1. [Completed implementation boundaries](#topic-3)
1. [Recent delivery evidence](#topic-4)
1. [Panel dependency](#topic-5)
1. [Remaining work](#topic-6)
<!-- /contents -->

> Historical snapshot from 2026-12-17. Use the [integrated status](../status.md) for later changes.

At that point, the project remained in development and was not ready to
replace the legacy production service. The weighted progress percentage is
withdrawn; it did not describe completed customer functions.

The authoritative function states are in [the acceptance register](../acceptance.md).
The current counts across candidates are 12 functions verified on the stand,
10 connected, 5 with implementation and 5 not started. Each row states its actual
boundary. Code
and green checks alone do not count as complete user acceptance.

<a id="topic-1"></a>

## Current stage

The [publication follow-on](../catalog.md#native-publication-follow-on-candidate)
connects reviewed bot-only publication/withdrawal and bounded all-state offer and
period browsing. Published and hidden offers support confirmed metadata and
period edits. Tariffs and periods can be moved by one place. Confirmed removal
checks order history, trial history and current native access. Customer preview,
renewal-window settings, native conformance and full stand acceptance are pending.

The assembled [reminder candidate](../expiry-reminders.md) passed full CI/Sonar and
combined actual template, manual/automatic delivery, history, restart and native
failure/recovery acceptance. Original settings, content and native access were
preserved. Full F28 still needs real commercial controls, the genuine new-trial
lifecycle and legacy-history cutover.

The [broadcast candidate](../broadcasts.md) and its preview-reuse correction passed
full CI/strict Sonar and actual native formatting, four audiences, URL editing,
restart and cancellation checks. Bot migrations 45–46 were applied only to the
isolated test profile; applied 1–46 are immutable. F25 remains Connected until
successful nonadministrator text/photo delivery is exercised with a second
authorized test actor. No real recipient broadcast has been attempted.

The [Telegram proxy candidate](../telegram-proxies.md) passed full CI/strict Sonar
and combined actual metadata, paid/public rights, pagination, shared-switch,
restart and native-error acceptance. It shares the existing main-menu switch
and adds bot migration 47 only. Genuine-new-trial rights and final deletion
through Telegram remain unaccepted. Proxy server infrastructure and the native
schema remain outside this bot.

The [monitoring candidate](../monitoring.md) passed full CI and strict Sonar and is
active on the isolated stand. Telegram Desktop accepted the admin report periods,
refresh, return and service restart. Ordinary-customer and genuine-trial evidence,
unavailable-source behavior and remaining business projections are still pending.
The independent external-source
candidate has code for administration and inputs but is not part of this branch;
its root activation, migration and native write guarantee remain incomplete.

The trial-settings follow-on candidate connects confirmed one-field edits for
duration, retention, repeats and cooldown, reuses the shared menu issuance flag
and SQL description editor, and provides a read-only inherited-conditions
preview. It appends bot migration 41 only. Actual duration/cancel/confirmation/
restart, switch round trips, zero retention/cooldown edits and restoration,
and formatted description/source-return acceptance is recorded. The settings
rehearsal is finished with original values and roles restored. Existing native
access is preserved; cleanup/conversion and
complete actual trial acceptance remain outstanding.
See [the settings boundary](../new-trials.md#administrator-settings-candidate).

The [bot-restriction candidate](../customer-restrictions.md) connects block/unblock
to the existing administrative profile, shared input and confirmation. Durable
reason/history and private-action checks change no VPN access or money handling.
It appends bot migration 40 after the new-trial candidate. Actual dedicated-bot
administrative confirmation/cancel/restart and directory-return acceptance is
recorded. The ordinary-participant message/callback, restart, rejected old
administrator callback and owned-card-after-unblock flow also passed. Original
roles were restored; F24 is verified at the bot-access boundary.

Panel PR disposition is complete: panel PRs #41–#45 and dependent bot draft #76
are closed unmerged and rejected as integration targets.
Existing native API operations must be used first. No additional panel method is
justified merely to replace an obsolete PR. A demonstrated missing exposure may
receive a minimal wrapper around existing native logic, without schema or
behavior changes. Panel merge/deployment remain prohibited for this work.

Bot main includes native reads, marker recognition, catalog/runtime replacement,
the read-only subscription browser and bot-only catalog-label import through
PR #81. Its final head `278829f` passed 2,540 Linux CI cases at 95% coverage,
both required checks and Sonar with zero unresolved findings and an OK gate.
It merged as `035daeb` and passed actual native subscription-card acceptance.
Native paid application, new trials, complete commercial UI and actual-copy
migration are not accepted yet.

PR #82 (`4f8401c`) passed 2,579 Linux CI cases and strict Sonar checks. Its
dedicated-bot URL reveal/copy/restart rehearsal passed, but actual native HAPP
requests return 400 while normal and Clash requests succeed. It remains open
and unmerged; the panel owner must resolve installed API conformance. The
independent F26 direct-message scenario passed full CI/Sonar at `bed0951` and
actual dedicated-bot acceptance: exact/ambiguous recipient lookup, formatted
preview/edit, cancellation, restart/refresh, confirmed delivery and terminal
rejection. It changes no panel capability or schema.

F26 merged in PR #83 at `7e1ded8`. F22's All/search/pages/shared-profile
boundary passed actual dedicated-bot acceptance, including username changes and
restart, and merged in PR #84 at `3b1a7f5`. F22 remains Connected until complete
Active acceptance. The new-trial candidate supplies a real grant-backed reader,
explicit first issuance and read-only uncertain recovery. Full trial lifecycle
and live acceptance remain outstanding; see [new trials](../new-trials.md).
Its follow-on candidate adds bot-only completion/repeat history in migration
39; it is deployed on the isolated test profile but is not accepted as a complete
live trial lifecycle.

[The panel reassessment](../panel-api-reassessment.md) and
[current contract](../panel-contract.md) define the corrected boundary.
Earlier revision-specific results remain in the
[implementation ledger](../implementation-ledger.md). Historical percentages in
that ledger are withdrawn accounting, not current progress or authorization.
The [final PR disposition](../panel-pr-disposition.md) records the verified closed,
unmerged state of the rejected proposals. No replacement panel API is currently
justified for their identified operations. Native scenario acceptance continues.

<a id="topic-2"></a>

## Verified runtime

The last checked dedicated test runtime is PR #94 code revision `7bbf0c7`,
schema 48, using an isolated profile. Its predecessor databases/configurations
remain unchanged. Candidate code passed the full existing Actions workflow,
both required checks and strict Sonar with zero unresolved findings/gate OK.
Partial actual Active/profile-return/unavailable-trial acceptance is recorded
in [new trials](../new-trials.md#checked-candidate-and-partial-stand-evidence).
PR #82's original schema-36 database and
configuration remain intact for its pending panel conformance rehearsal.
Earlier FAQ, support,
welcome, catalog draft/period, information/link and menu rehearsals are recorded
in their feature documents. They include actual Telegram API/Desktop actions,
confirmation-only changes, service restarts, saved receipts and restoration of
the original test settings and copy. Previous rehearsal fixtures are finished;
they must not be reseeded or restored as if still pending.

Migrations 1–48 have been applied on the stand and are immutable. Future schema changes
append new migrations. The latest guarded online snapshot/upgrade preserved all
70 earlier tables and migration checksums. F26's isolated profile added bot migration 37
without changing the original subscription rehearsal database. The optional
payment adapter is installed but disabled in the test service configuration.
The installed panel code/process and production service have not been changed
by this work. Synthetic native clients were created through the normal lab API.
Read acceptance preserved the complete native schema and all client values.

Actual Telegram/Desktop evidence covers seven matching accesses (including
manual markers), five excluded records, in-place arrows, expiry/enable/delayed
states, finite/unlimited traffic, long Unicode text pages, restart refresh,
owner-change denial/restoration, API failure/recovery and close revocation.
The new link controls and cyclic-reset rows still need their own candidate
acceptance; the preceding evidence does not establish those new behaviors.

The existing panel load API returns its computed public subscription URI; no
new endpoint is needed for URLs. Installed group/IP routes still redirect and
are not treated as verified capabilities. The old panel database and the native
fork's schema differ independently of bot integration. Whether the panel's own
normal legacy-import migrations are allowed remains an explicit compatibility
decision; no unchanged-copy startup or cutover readiness is claimed.

Runtime initialization and deployment remain explicit. Importing modules does
not initialize databases, connect to Telegram, start jobs or change the panel.
Only the separate test bot is authorized for development. Credentials and live
acceptance records remain outside Git.

<a id="topic-3"></a>

## Completed implementation boundaries

| Area | Implemented and checked | Still required |
| --- | --- | --- |
| Content and support | SQL copy/entities, FAQ management, media/albums, shared input/navigation, support messages/history/notices, cleanup and closure | Remaining administrative variants and broader client acceptance |
| Menu and information | Independent feature controls, confirmation, native links, durable keyboard refresh and active-input deferral | Commercial admission remains independently enforced |
| Customer identity | Stable customer references, current Telegram identity and TGID/PLAN recognition including manual access | Complete commercial profile and directory screens |
| Catalog | Draft metadata, independent periods, selected native groups, confirmed publication domain | Full publication and sales UI, live panel conformance and usage guards |
| Commercial orders | Immutable purchased snapshots, exact change pricing, qualified purchase admission and a global customer hold | Qualified renewal/change/trial flows, closure and application |
| Provider integration | Strict bounded GET/POST, exact arithmetic, buyer-fee rule, frozen one-send creation, durable callback inbox and independent reconciliation | Runtime acceptance and full financial lifecycle |
| Panel adapter | Native GET, marker/current-owner reads and runtime/catalog configuration without panel storage/enrollment | URL/IP acceptance, installed group-route conformance and full commercial application |
| Payment evidence and recovery | Immutable references/receipts, explicit administrator recovery, strict independent verification and atomic persistence | Runtime controls, terminal/late-payment transitions, reversals and referrals |

Recovery never resends a claimed create request, fabricates a checkout URL or
overwrites a different provider reference. Confirmed money, technical application
and notification remain distinct facts. Pending, unknown or disputed status does
not create verified money; a later dispute does not delete the original receipt.
Neither elapsed expiry nor an observation releases a commercial hold.

The owner-scoped financial read component combines these facts in one SQL
snapshot. Its 122 composed local cases passed, with 100% statement/branch coverage
of the new component. It adds no migration, HTTP call, mutation or runtime entry.
PR #66 passed its final full CI/Sonar checks and merged without a deployment.

<a id="topic-4"></a>

## Recent delivery evidence

Both required checks, an OK Sonar quality gate and zero unresolved findings were
verified on each final head before the following bot PRs merged.

| PR | Boundary | Final head | Merge | Linux CI | Coverage |
| --- | --- | --- | --- | ---: | ---: |
| #59 | Qualified purchase admission | `f304b7c` | `d9c8523` | 1,526 | 94% |
| #60 | Provider GET and payment verification | `8eec164` | `c509dc2` | 1,639 | 94% |
| #61 | Durable payment evidence | `28be8df` | `206f94f` | 1,676 | 95% |
| #62 | Exact invoice-create wire contract | `4a8b86d` | `b671d07` | 1,746 | 95% |
| #63 | Durable one-send issuance | `57dede1` | `df5ef6c` | 1,795 | 95% |
| #64 | Real create transport and advisory expiry | `5d54eb8` | `8681eaf` | 1,856 | 95% |
| #65 | Verified existing-transaction recovery | `15793ad` | `2869bbf` | 1,908 | 95% |
| #66 | Consistent owner-scoped financial reads | `7399429` | `987ace2` | 1,927 | 95% |
| #67 | Current status and preserved implementation history | `cafeb05` | `2187ae1` | 1,927 | 95% |
| #68 | Durable authenticated callback intake | `cd770a2` | `fae277b` | 2,022 | 95% |
| #69 | Independent fenced provider reconciliation | `7266fe7` | `21c6bb0` | 2,075 | 95% |
| #70 | Explicit bounded HTTP and worker lifecycle | `1443494` | `cbc0dea` | 2,160 | 95% |
| #71 | Native runtime, upgrade and privacy evidence | `d28f53c` | `51e4706` | 2,160 | 95% |
| #72 | Atomic closure of never-requested orders | `290eae7` | `ddad991` | 2,198 | 95% |
| #73 | Fenced cancellation, late money and paid obligations | `664bfe3` | `39ede66` | 2,241 | 95% |
| #75 | Old proposed command adapter; architecture now stopped | `d5131d1` | `a50d0da` | 2,302 | 95% |
| #77 | Native API reads and marker-based customer access | `193b1d3` | `a08f6f6` | 2,409 | 95% |
| #78 | Native catalog groups, runtime and compatible order targets | `65f582f` | `ff1dec5` | 2,454 | 95% |

The focused 19-case read suite passed after the final test-assertion clarification.
The earlier combined read/order/recovery/evidence set passed 122 cases. Final
head `7399429` subsequently passed its own exact-head full CI and Sonar before
merge. New runtime commercial acceptance remains pending.

The durable callback-intake boundary authenticates before decoding, saves
normalized immutable events and atomically requests independent reconciliation.
Repeated delivery preserves the event but advances the requested generation;
completion of an old read leaves a newer request pending. Subscription-status
subjects are not payment transactions. All 225 expanded local callback/failure/
upgrade/recovery/read/startup cases passed at 98% component coverage; decoder and
codec reached 100%. Its storage is now applied on the dedicated test host.
The inbox component itself starts no endpoint or worker and applies no access.
Exact-head CI/Sonar are required for every PR; complete commercial acceptance remains pending.

The final 95 callback/failure/upgrade cases passed after explicit merchant-scoped
event and queue reads; the cross-merchant rejection was first reproduced and
then verified against native SQL. Migration 31 did not change for this fix.

Independent provider reconciliation now uses the same queue for callbacks and
scheduled reads of issued references. Native enrollment is atomic, claims are
committed before GET, and confirmed money/provider observations/work progress
commit together. Superseded claims cannot mutate financial facts; newer callback
generations remain pending. The initial 82 predecessor regressions, 30 new core
scenarios and combined 99 read/recovery/race/HTTP/upgrade/evidence cases passed.
The expanded 212-case regression passed at 97% component statement/branch
coverage, with 100% queue, frozen-attempt and common financial-read coverage.
PR #69 passed its own exact-head CI/Sonar and merged.
No live payment or panel command is enabled. Complete commercial acceptance
remains outstanding.

The optional payment runtime adds bounded local callback HTTP,
sequential background reconciliation and explicit resource ownership after the
prototype identity/webhook guards. Missing payment settings keep it disabled.
The 155-case local adapter, lifecycle, configuration, client and database set
passed at 98% combined runtime/database coverage. PR #70 passed all 2,160 Linux
CI cases at 95% coverage and exact-head Sonar with zero unresolved findings.
The direct test-host upgrade preserved configuration and left the panel process
and binary unchanged. Default-off startup opened no callback port. A separate
synthetic SQL/local-TCP exercise on the installed Linux release retained a
duplicate during provider GET, completed both generations with two independent
reads and one receipt, preserved the hold and closed all resources. Provider
responses were synthetic; no real collection or panel command occurred. See
[payment-runtime.md](../payment-runtime.md).

The next local-closure component allows only positive-charge orders whose
provider-create request was never claimed. Ownership, proof, immutable closure
and release of exactly that hold are atomic. Referenced or uncertain invoices
remain blocked; replay cannot delete a newer hold. Common financial reads expose
closure independently. All 150 composed local cases and the final 38 focused
cases passed, with 100% closure/shared actor-store statement and branch coverage.
Migration 33 appends storage and is undeployed; applied definitions 1–32 did not
change. PR #72 passed 2,198 Linux CI cases at 95% coverage and exact-head Sonar
with zero unresolved findings before merge. No customer cancellation handler
is exposed. Interface acceptance remains required. See
[local-order-closure.md](../local-order-closure.md).

The lifecycle component adds independently fenced provider cancellation,
atomic paid-obligation enrollment and admission checks against unresolved order
history. Late confirmations retain money, purchased terms and newer siblings;
no paid application is asserted. All 270 composed local cases passed at 100%
closure/obligation statement and branch coverage. Migration 34 is additive and
undeployed, with definitions 1–33 unchanged. The accepted test runtime remains
schema 32, payments disabled. PR #73 passed its own final-head 2,241 Linux CI
cases at 95% coverage and Sonar with zero unresolved findings and an OK gate
before merge. Full commercial acceptance remains required. See
[paid-order-lifecycle.md](../paid-order-lifecycle.md).

<a id="topic-5"></a>

## Panel dependency

PR #78 replaces runtime configuration, catalog selection/forms,
publication and purchase target representation with native group facts. Bot
migration 35 appends selection storage; frozen definitions 1–34 and prior rows
are retained. Native snapshots use v2 while historical v1 canonical bytes and
hashes remain unchanged. Focused checks cover exact Unicode names,
callback limits, source/owner guards, restart/replay, concurrent writes and
rollback/retry. Its final head passed 2,454 Linux CI cases at 95% coverage and
both exact-head checks, with zero unresolved Sonar findings and an OK gate.
Live native acceptance remains required; no deployment accompanied the merge.

Purchase admission now requires an explicit bot application policy and new-trial
facts. No default policy enables collection. Old TEST cards/history are not
scanned or imported. The next read-only candidate connects SQL PLAN aliases and
the first real paid-subscription card with in-place arrows. Its existing access
membership includes valid manually created clients without payment provenance.
Native IP/URL integration, commercial actions, application/recovery and the new
trial lifecycle remain pending. The existing test runtime and panel have not
been changed by these candidates. See [subscription reading](../subscription-reading.md).

The native replacement candidate now reads existing clients, full cards and
group names. Recognized manual access needs no history/enrollment; current
owner is rechecked on exact detail reads. Its initial 145 native/marker/shared
transport cases and 17 subsequent owner-read cases passed locally, with strict
mypy on ten source files. PR #77 passed its final 2,409-case Linux suite at 95%
coverage and both exact-head checks, with zero unresolved Sonar findings and an
OK gate before merge. Live/runtime acceptance remains required. See
[native-panel-reads.md](../native-panel-reads.md).

The reference panel main is `1104c59`, source-rechecked on 2026-12-15. Native
client list/detail, edits, groups, IP and statistics already have API exposure.
They must be used first, with their actual limitations. The old proposed
integration API is not the installed native administrator API.

- [Panel PR #41](https://github.com/serbo26-lab/s-ui-node/pull/41) contains the
  versioned read-contract proposal and acceptance boundaries.
- [Panel PR #42](https://github.com/serbo26-lab/s-ui-node/pull/42), head `842fd2e`,
  contains a separately enrolled, scoped group-only implementation. All nine
  checks, the OK Sonar gate and zero unresolved findings were verified.
- [Panel PR #43](https://github.com/serbo26-lab/s-ui-node/pull/43), head `bc2fbd5`,
  adds explicit local operator enrollment of an existing native client to its
  confirmed integration/customer, stacked on #42. All nine checks passed,
  including native SQLite, race, backup and CLI cases; Sonar has zero unresolved
  findings and an OK gate. It adds no subscription route or entitlement command.

- [Panel PR #44](https://github.com/serbo26-lab/s-ui-node/pull/44), head `549d103`,
  adds binding-dependent reads and persistent client revision machinery.
- [Panel PR #45](https://github.com/serbo26-lab/s-ui-node/pull/45), head `2f3ec3c`,
  adds a bot-specific native command journal, restriction policy and worker.

All five PRs and dependent bot PR #76 were subsequently closed unmerged; see the
verified [final disposition](../panel-pr-disposition.md). Their storage/enrollment
architecture is rejected for this migration. Historical passing checks prove
component behavior, not architectural compliance. No panel deployment occurred. See the
[per-PR inventory and correction](../panel-api-reassessment.md). Do not implement
missing guarantees by quietly adding panel state or changing its native jobs.

<a id="topic-6"></a>

## Remaining work

1. Complete upstream TLS/provider callback registration and process-restart
   acceptance of enabled reconciliation in an authorized test integration.
   Default-off upgrade and isolated native HTTP-to-money composition are verified.
2. Complete the terminal/late-payment interface, confirmed application and hold
   release, serialized native API writes, reversals, referrals and approved free
   changes. Preserve paid terms and honestly retain ambiguous outcomes. Stars is
   excluded from the agreed new commercial scope; preserve its source archive
   as required rather than reintroducing a payment feature.
3. Implement native API reads and current TGID/PLAN recognition without changing
   the panel schema or registering clients. The user's clarified rule accepts
   matching manually created access; no origin evidence is needed. Old trials
   and old trial eligibility are not imported into the new trial system. Verify
   native API conformance and add only missing exposure of native functionality.
4. Finish publication, purchase, renewal, tariff change, trial, subscription,
   shared profile and payment/user administration scenarios. Retain the current
   source/page on Back and recheck identity, role and state at action boundaries.
5. Complete bans, direct messages, broadcasts, remaining configuration, proxy and
   external-source ownership scenarios using the shared repositories and ports.
6. Rehearse the full legacy-data migration, reconciliation and recovery on the
   authorized test environment. Complete mobile and independent-account/client
   acceptance. Production cutover requires separate explicit authorization.
7. Finish historical Git privacy cleanup and hosted-reference/cache verification.
   Current tracked-file checks pass, but they do not prove historical removal.
   The private sanitization candidate has not been published and must be
   refreshed against the final repository state.

All repository examples, tests and PR descriptions must use invented data.
Operational addresses, Telegram identities, credentials, runtime databases and
workstation paths do not belong in public documentation or fixtures.
