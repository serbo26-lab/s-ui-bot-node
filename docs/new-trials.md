# New trial access

[English](new-trials.md) | [Русский](new-trials.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Checked candidate and partial stand evidence](#topic-1)
1. [First issuance](#topic-2)
1. [Mutation and recovery](#topic-3)
1. [Shared reads and UI](#topic-4)
1. [Completion and repeat eligibility](#topic-5)
1. [Remaining work](#topic-6)
1. [Administrator settings candidate](#topic-7)
1. [Checked settings deployment](#topic-8)
<!-- /contents -->

F19 connects issuance, administration, conversion, repeat eligibility and
conditional cleanup. Full live lifecycle acceptance remains outstanding.
[Purchase checkout](purchase-checkout.md#which-card-is-purchased) uses the
same retention boundary as inventory, independent of cleanup. Changing
retention cannot retarget an already reserved order.

<a id="topic-1"></a>

## Checked candidate and partial stand evidence

Code revision `beb6593` passed 2,680 Linux CI cases at 95% coverage, both
required checks and Sonar with zero unresolved findings and an OK gate.
It was installed on an isolated clone of the dedicated bot profile. Bot
migration 38 preserved all previous tables, data and content; the prior profile
remained available unchanged. Panel code, schema and client values were preserved.

Actual Telegram acceptance verified Active with an existing paid owner and an
empty new-trial history, exact return from the shared profile, the unavailable
trial entry and repeated refresh without a grant. This is partial F22/F19
evidence. Native group endpoints were unavailable on that revision, so no successful
first-issuance or complete trial-lifecycle acceptance is claimed.

<a id="topic-2"></a>

## First issuance

Opening the entry is read-only. Only **Get trial** on a current screen creates
access. Refresh and menu rendering never reserve or create a client.
The current actor, known customer and enabled feature are checked before the
bot reservation and native request claim.

Any native client with the numeric TGID in `desc` blocks issuance, including
disabled, expired, old TEST and unmatched PLAN clients. Failed, malformed or
duplicate-ID observations never prove absence. Paid membership is narrower and
must not supply this eligibility test. Old trials/history are not imported.

For a new trial R01 selects the lowest total price of at least one RUB among enabled public periods,
before discounts. Ties follow offer order/key, then period order/key. A broken
mapping for the cheapest period is unavailable, rather than a silent upgrade to
a different basis. The native group is rechecked and must contain whole-node
assignments, where the panel implements credential generation.

If a cheaper legacy public period costs less than one ruble, automatic inheritance for existing trials pauses until the operator fixes the catalogue. Review the intended basis before repricing. This protects existing grants during the transition.

Duration is independent, initially ten days. Quota and reset terms follow the
winning period. A neutral `sub_` name contains 128 random bits, without tariff,
trial type or TGID. The panel generates credentials and subscription content.

<a id="topic-3"></a>

## Mutation and recovery

The adapter uses the existing form `POST apiv2/save`, `object=clients`,
`action=new`, JSON `data`. Empty credentials are intentional. This request is
never a partial edit. The normal native client service owns group inheritance,
generation, enforcement and resets. No panel schema or behavior changes.

Bot migration 38 adds settings and grant attempts only to the bot database.
`BEGIN IMMEDIATE` retains the source and target; a conditional claim precedes
the single native request. Sibling clicks share that grant. A claimed request
is never resent after timeout, rejected envelope or interruption.

Before a request is claimed, an explicit issuance action may refresh changed
basis/settings or an expired reservation. It preserves the same grant and Name,
rechecks native absence and the current group, and conditionally replaces only
the unstarted target. The claim compares that exact source and target; a stale
sibling cannot send an earlier payload. Started requests remain immutable.

Readback correlates exact Name, ID, desc and target fields. The directory
and detail must agree on a positive native `createdAt`. The same bot transaction
marks the grant issued and records that native timestamp in
`issued_trial_identity`. Local reservation and confirmation times are separate.
Traffic can advance before observation. Recovery preserves it. Missing or conflicting evidence
remains `recovery`. Its button performs native reads and saves the bot receipt
only. History survives native deletion; it authorizes another grant only under
the completion and current-policy checks below.

There is no native conditional create against a prior TGID observation, durable
operation ID or transaction spanning both databases. The bot serializes its own
requests but cannot atomically exclude a concurrent manual creation. Current
state is not proof of unique historical causation. These limits do not authorize
a registry or DDL in the panel.

<a id="topic-4"></a>

## Shared reads and UI

New trial access requires the latest issued grant, the same native ID,
exact Name, recorded positive `createdAt` and matching trial desc. The same
check protects subscription links, directory membership, proxy rights,
reminders, external links, inherited group settings and paid conversion.
A completion inferred from a paid marker also requires the same native identity.

A grant predating migration 62 may lack original creation evidence. Keep its
history and existing monitoring facts. Do not copy identity from a current
look-alike, issue a trial link, infer a new ending or act on that client.
If a candidate with its old name or ID is still present, pause conflicting
purchase attempts for review. Existing TEST clients never enter trial history
through migration. Paid membership continues to use current commercial markers,
including valid manual clients, independently of any grant history.

Paid and new trial access share the existing card and arrows. Trial type is
explicit. The administrative directory reads actual new grants: genuinely empty
history differs from an unavailable native observation. Enable/expiry report
current access; native depletion/reset remain panel responsibilities. SQL owns
all copy and preserves existing, empty or deleted values. Keyboard rebuilding
uses current eligibility; old entries are checked again before issuance.

<a id="topic-5"></a>

## Completion and repeat eligibility

Bot migration 39 appends completion observations and a stable grant sequence.
Applied migration 38 remains unchanged. Only issued new grants are observed;
old TEST clients, reserved attempts and uncertain requests never become imported
history. The first recorded completion survives native removal and restart.

A current matching trial's elapsed expiry supplies the finish time. Disabling
it before expiry does not invent an ending. A matching recognized paid marker
records an observed conversion without manufacturing a payment. If the native
client disappeared before its completion was observed, the bot conservatively
uses the observation time: the API cannot prove when an external deletion
happened. Native errors or conflicting identity do not prove completion.

Repeated issuance requires the current repeat switch, the current cooldown
elapsed since recorded completion, and confirmed absence of every native TGID
client. Reservation and final claim recheck history atomically. Changing the
repeat policy before an unstarted request is claimed can stop it; unknown
started requests remain read-only recovery. Simultaneous repeats share one
reservation, including a zero cooldown and equal creation timestamps.

An explicitly started worker observes at most 32 issued grants per cycle and
never edits or deletes a panel client. It shares the existing direct-message
worker's lifecycle utility; failures retain pending work and log only their
exception class. This component is locally checked, not live lifecycle
acceptance. The component passed final-head checks at `af08eab` and is included
in the dedicated bot's isolated `35bd8f3`/schema-40 profile. No real new grant
had been issued at that point. Earlier profiles and native clients remained unchanged.

<a id="topic-6"></a>

## Remaining work

The assembled branch connects administration, in-place paid conversion,
repeat eligibility and a bounded worker for inherited technical terms. Basis
updates are asynchronous and can defer during commercial work. The original
API supports retention assessment. With the optional conditional API enabled,
the worker also checks the latest grant, original creation time, recorded
expiry, current retention policy and outstanding commercial or maintenance work
before deletion. A stale revision cannot delete a changed card. An older grant
without original creation evidence stays protected. See the [local harness](cloud-acceptance.md).
Complete Telegram and real agent lifecycle acceptance remains outstanding.

Installed group routes and credential generation must pass native conformance.
Actual dedicated Telegram/API tests must cover first grant, repeated/concurrent
actions, uncertain outcomes, restart and ownership changes. HAPP conformance is
the separate F14 dependency. Local fixtures are not live acceptance evidence.

<a id="topic-7"></a>

## Administrator settings candidate

Sales opens the trial settings card. The global new-issuance switch is the same
`Feature.TRIAL` policy used by menu administration. There is no second enabled
flag. Duration, retention, repeats and cooldown use the existing `trial_settings`
row. One field is staged at a time; toggles also require confirmation. Native
clients and existing grant targets are not rewritten when settings change.

Bot migration 41 adds owner-bound forms only. Migrations 1–40 remain unchanged.
The shared input coordinator and form sessions commit the conditional policy
update, saved receipt and input completion in one bot transaction. A concurrent
administrator's change rejects the old preview. The global switch also checks
the previewed menu-policy revision. A replay returns its saved receipt even
after a later menu change, rather than reapplying the old switch. Current role,
source, expiry and form revision are checked. Cancellation publishes no change.

Duration affects new grants only; repeat eligibility uses current policy.
Retention is a stored setting in the original profile. Automatic deletion
uses the current value only when conditional writes are enabled and all
ownership and payment checks pass. Day counts require ASCII integers.
Duration is positive, retention and cooldown are nonnegative, and the bot
rejects an unrepresentable UTC expiry before confirmation.

Description editing uses the single SQL `trial.description` slot and the shared
native-entity editor. Empty/edited/deleted content is never replaced by seeding.
The editor restores the original trial-settings source, while existing
information-editor returns retain their original routes. Long descriptions use
same-message pages in both the administrator's read-only preview and customer
preview. Paging and refreshing cannot issue access; the issuance action still
checks current eligibility and policy.

The administrator can inspect current inherited public-period terms, group,
quota/reset and group IP/location facts. This uses the existing native reads,
shared period/group presentation and the same customer-preview body. A failed
or changed basis is explicitly unavailable. It never saves a panel client or
bypasses customer eligibility. No trial group, node, IP or quota editor is added.

Focused local scenarios exercise confirmation/cancel/edit, restart, duplicate
commands, two administrators, role loss, invalid days, shared menu changes,
new-duration issuance, preservation of issued clients, formatted SQL copy,
long previews, native-read failure/recovery and schema-40 upgrade preservation.
Full latest-head Actions/Sonar and actual dedicated-bot acceptance remain
required. No production or panel change is part of this candidate.

<a id="topic-8"></a>

## Checked settings deployment

Revision `5daca72` passed 2,774 full Linux CI cases at 95% coverage, both
required checks and strict Sonar with zero unresolved findings and an OK gate.
It was deployed only to an isolated dedicated-bot profile. The offline upgrade
from bot schema 40 to 41 preserved all 68 prior tables, data, migration checksums
and existing SQL content. Previous profile/configuration and native panel
clients, full schema and service remained unchanged. The bot is active without
automatic restarts; no native trial was issued during this upgrade.

Actual Telegram acceptance subsequently exercised invalid duration input,
cancel without publication, confirmation after a real restart, issuance and
repeat switch confirmation in both directions, native bold description preview/
save/restart/refresh, restoration of the original SQL text, and return to the
same settings/sales source message. Temporary policy values were restored.
Native clients/schema/service and the earlier bot profile remained unchanged.
The unavailable inherited-conditions preview and refresh issued no access.

Actual retention and cooldown editors also accepted zero only after confirmation.
Both values were restored through Telegram, survived a real restart and refresh,
and returned through the same sales source to the administrator menu. The private
settings rehearsal is finished with original policy values, description and roles
restored, no issued grant and unchanged native clients/schema/service.

This evidence does not complete F19. Protected cleanup, paid conversion and
immediate basis updates remain tracked separately. Installed
group API conformance is still an external prerequisite for a positive native
issuance and inherited-condition scenario. No local fixture proves that API.
