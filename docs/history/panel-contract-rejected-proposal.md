# Panel integration contract

[English](panel-contract-rejected-proposal.md) | [Русский](panel-contract-rejected-proposal.ru.md)

<!-- navigation -->
[Overview](../../README.md) · [All guides](../index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Existing capabilities and limitations](#topic-1)
1. [Proposed integration namespace](#topic-2)
1. [Entitlement commands](#topic-3)
1. [Operation result](#topic-4)
1. [Read projection](#topic-5)
1. [Contract acceptance](#topic-6)
<!-- /contents -->

> Historical rejected proposal. The PRs described as open below [closed without merge](../panel-pr-disposition.md) on 2026-12-15. Do not configure this namespace.
The [current boundary](../panel-contract.md) and
[compatibility reassessment](../panel-api-reassessment.md) supersede its storage,
enrollment, ownership and paid-operation assumptions. Statements retained
below belong to the historical proposal and are not current acceptance claims.

Status: proposed v1, with source implementations in open panel PRs #42–#45.
Installed integration API acceptance remains pending. Legacy API evidence is
pinned to S-UI Node commit `5aceb1610d0f6bca046bdb979c07fdcb5b5ff604`.
Refresh that baseline before implementing a panel PR.

The reference was refreshed on 2026-12-13 to `1104c59`. Its intervening change
updates documentation only; the inspected API code remains source-identical to
the pinned evidence above. The bot
read adapter is built against the proposed fixtures in
`tests/fixtures/panel/v1.json`. The command adapter adds native coordinator
vectors in `tests/fixtures/panel/commands-v1.json`. Neither is connected to the existing test panel.
It does not use administrator tokens or legacy client endpoints.

Panel [PR #41](https://github.com/serbo26-lab/s-ui-node/pull/41) contains a
reviewable read OpenAPI proposal, synthetic examples, static checks and the
required entitlement acceptance boundary. It remains open and does not
implement endpoints or authorize a panel deployment. The minimum read schema
matches this adapter. The coordinated proposal now includes assigned-location
count and effective group IP policy plus a direct selected-profile read.
Lifetime traffic, current effective IP statistics and history still require
read-model additions before complete subscription screens are accepted.

<a id="topic-1"></a>

## Existing capabilities and limitations

The panel serves `<webPath>/apiv2` with a `Token` header and a common
`success/msg/obj` envelope. HTTP 200 alone does not mean success. Tokens have
administrator-level access. Client lists are not paginated; a full read by ID
and the reduced all-client list have different field completeness.

`POST /save` client edits are full saves. Omitted counters can request a traffic
reset. There is no client revision, caller operation key or durable
operation-result lookup. Consequently, these endpoints must not implement
the new bot's paid write path. Node-level desired/applied revisions are not a
substitute for a per-order operation result.

The panel already owns group inheritance, native subscriptions and IP-limit
enforcement. Keep these functions there. Do not fetch complete credentials
merely to show a customer's subscription card.

<a id="topic-2"></a>

## Proposed integration namespace

Use `<webPath>/apiv2/bot/v1`. A dedicated integration token is restricted to
the bot namespace and its own customer bindings. HTTP status and a stable
error code describe failures; human-readable error messages are not parsed.

| Method and path | Contract |
| --- | --- |
| `GET /capabilities` | Contract version, supported commands, link formats and limits |
| `GET /access-profiles` | Paginated panel-managed technical profile references |
| `GET /access-profiles/{id}` | Fresh selected group projection for selection/publication checks |
| `GET /customers/{customer_ref}/subscriptions` | Owner-filtered cursor pagination |
| `GET /subscriptions/{id}` | Revision, access state, totals, reset state and URLs |
| `POST /commands` | Atomic, idempotent entitlement command with a separate execution attempt |
| `GET /commands/{operation_id}` | Owner-scoped durable outcome; optional historical attempt |
| `GET /subscriptions/{id}/entitlement-context` | Fresh owner, native revision, profile revision and access-review state |

`customer_ref` is a stable bot-owned customer ID. A controlled import can bind
legacy clients after confirming TGID ownership; a displayed description is not
long-term authorization. Binding namespace and ownership are enforced server-side.

<a id="topic-3"></a>

## Entitlement commands

The immutable `command` contains the installation, operation, customer,
subscription and profile references, kind and typed arguments. Renew requires an
immutable order reference; access control has none. The separate `execution`
contains its attempt identity and current native/profile fences. Use the same
business identity and conditions for recovery. An exact attempt replays its
stored decision. A new reviewed attempt can follow only a known rejection,
references that rejection, and preserves the business hash. Different conditions
under the same operation or order conflict. The attempt hash also covers its
execution arguments. See [panel commands](../panel-commands.md).

The source candidate supports only `renew` and `access_control`, with explicit
per-credential grants. Existing and rotated credentials are read-only by default.
Required future kinds are `provision`, `convert_trial`, `change_plan` and
`revoke_payment_effect`; none is advertised by the current candidate.
Profile migration is a separate administrative command.
Provisioning generates all necessary credentials in the panel, including
local-only profiles. Existing clients retain their technical identity and URLs.

Renewal adds the purchased period to `max(current_expiry, server_time)` under
the panel transaction. Plan changes preserve expiry and apply explicit quota
and reset rules. A reset is never inferred from omitted counters. Commands
against an existing subscription include `expected_revision`; stale revisions
return `revision_conflict` before mutation. The bot must re-evaluate the
commercial context rather than silently overwrite the administrator's edit.

The panel's operation record contains original entitlement effect, client ID,
before/after revision and result. Revocation references the original operation,
never blindly subtracts from the current expiry. Ambiguous reversals require
manual review and must not remove rights bought by another payment.

<a id="topic-4"></a>

## Operation result

The current result separates the business aggregate, immutable selected attempt
and effect from current propagation:

- `operation_state`: `committed` or `rejected`;
- selected `attempt`: identity, request hash, sequence, decision and revisions;
- immutable `effect`: before/after desired access and commit timestamp;
- current `propagation`: local/remote delivery, observed revision and bounded code;
- business hash and exact installation, owner, operation, order and subscription references.

A historical rejected attempt can belong to an aggregate that later committed.
A pending physical delivery does not undo a committed purchased period. Unknown
transport outcome requires the saved operation/attempt lookup, not a new order.

Panel workers reuse native reconciliation. The bot reads this status; it does
not inspect every node or reconstruct server configuration.

<a id="topic-5"></a>

## Read projection

Return owner identity, subscription ID, display name, technical profile,
revision, enable/expiry, current and cumulative traffic, quota and reset state,
effective IP-limit status and data freshness. Unknown statistics are null with
availability information. Return authoritative HAPP, Clash and ordinary URLs
only for the bound owner. Never include full credentials in a list response.

Opaque cursors must have deterministic ordering and a documented maximum page
size. The bot treats the panel's full current counters separately from
downsampled history; incomplete history must not be presented as complete usage.

### Read wire format

Successful reads use HTTP 200 and a direct JSON object, without the legacy
`success/msg/obj` envelope. Errors use their HTTP status and
`{"error":{"code":"stable_code","retryable":false}}`. Do not put credentials,
URLs or client records into error messages. Integration authentication uses
the `Token` header with the dedicated, scoped integration credential.

Capabilities include `contract_version: "1"`, a stable `panel_id`, supported
`commands`, `link_formats`, required `supported_reads` and `max_page_size` in the
range 1..100. Read names are bounded, unique identifiers. Current operations are
`access_profiles.list`, `access_profiles.get`, `subscriptions.list` and
`subscriptions.get`. A group-only release advertises only the first two; an
unknown future name does not authorize an existing operation. Missing
advertisement is a protocol failure, not implicit compatibility. The bot checks
the configured panel identity before further reads. An unsupported contract
fails before any customer request.

Each adapter operation checks its advertised permission before issuing its
resource request. Explicit capabilities refresh replaces prior cached
advertisement; server authorization must still validate every request so cached
discovery never grants revoked access. Group directory and confirmation use
cases also check their read ports after a fresh identity/capability read. No
unsupported resource request, owner scan or legacy fallback is used to infer
availability. The proposed wire contract remains version 1 while undeployed;
this required field must be coordinated with the panel proposal before use.

Paginated reads accept `limit` and an opaque `cursor`, returning `items` and
nullable `next_cursor`. Lists contain safe summaries only. A detail request to
`GET /subscriptions/{id}` must also specify `customer_ref` in the query. The
server must verify that binding; the bot independently verifies both returned
IDs before exposing the result. List responses must contain only that owner.

`access_state` is panel-authoritative: `active`, `expired`, `disabled`,
`restricted` or `pending`. It must account for the complete access profile,
including the actual trial-quota semantics. A bot must not infer the end of
all access from an exhausted individual traffic quota. `kind` distinguishes
paid and trial access. Timestamps require an explicit timezone. Unknown usage
is null with `availability: "unavailable"`, never a fabricated zero. Available
usage includes both nonnegative integer counters and its measurement time.
Subscription URLs appear only in the owner-filtered detail, and are redacted
in object representations.

The adapter verifies TLS, ignores proxy environment variables, refuses redirects,
limits connections and response bodies, and performs one HTTP attempt per call.
Scheduling owns retry decisions; authentication/ownership failures are not
transient. Cancellation propagates. No entitlement-writing method is exposed
until atomic operation semantics are implemented and accepted in the panel PR.

### Configured group facts

`AccessProfile.name` is the exact native group name, preserving spelling and
case. Its opaque stable reference and revision come from the panel. The bot's
offer title is independent. A profile is a projection of actual configured
group access, not an additional bot-owned group registry. The bot neither
creates native groups nor infers one from an arbitrary client description.
The native model currently uses string group names rather than a versioned
group entity; stable references, revisions and authoritative local-only
selection still need panel implementation.

Required `locations` has `count` and `availability`. Count is the number of
distinct existing nodes assigned through native group membership, without a
health probe or a client's direct override. Available zero is valid for a
local-only group. An unavailable source has a null count, never zero. Native
group assignments, including assignments without existing clients, are actual
configuration; an empty legacy client list is not proof that a group is absent.

Required `ip_limit` has `mode` (`limited`, `unlimited`, `unavailable`) and `limit`.
Only limited mode contains a positive native unsigned-32-bit value. The other
modes require null. Compute group/default inheritance without any client
override. Native explicit zero means unlimited and does not inherit a finite
default. With global enforcement disabled, effective access is unlimited even
when a finite rule is configured. A failed/missing policy read is unavailable.
Do not silently substitute an advertised finite limit when it is not enforced.

The direct detail read has the same integration permissions as the directory.
Unknown and inaccessible references are indistinguishable. It performs a fresh
read on every call; the adapter rejects a response carrying a different profile
ID and does not scan all directory pages or retain a group-fact cache. Revision
must change with relevant assignments or effective group policy. Publication
and checkout must read current facts; this addition does not authorize either
operation ahead of a verified live panel API.

Panel [PR #43](https://github.com/serbo26-lab/s-ui-node/pull/43) adds an explicit
local ownership-enrollment candidate on top of the group-only implementation.
It binds one exact native client to a confirmed integration/customer and an
already-granted technical profile. Identical replay retains the same opaque
subscription reference; changed ownership or classification conflicts. Native
deletion retires the binding without losing history, and later numeric client-ID
reuse cannot inherit it. Revocation affects integration access only. The table
and integrity guards participate in native backup/restore. Mutable descriptions
and usernames never establish ownership.

The binding candidate exposes an internal owner-scoped lookup, not public
subscription endpoints or commands. Current credentials and exact grants are
checked on every lookup; a native group changed outside this enrollment requires
explicit resolution. Its original profile evidence is not a per-client
entitlement revision. Head `bc2fbd5` passed all nine CI checks and Sonar with zero
unresolved findings and an OK gate. The PR remains open; neither it nor its
dependencies have been installed by this work. Owner projections, atomic
commands and installed API conformance remain separate acceptance requirements.

Subsequent source candidates add the owner projections and command boundary:
PR #44 head `549d103` and PR #45 head `2f3ec3c` passed their own nine native CI
checks, an OK Sonar gate and zero unresolved findings. Both remain open and
undeployed. PR #45 also verifies the real local core and native reset jobs;
existing bulk edits/resets use explicit UPDATE so identity guards do not reject
legitimate updates or permit replacement. This is source-level evidence, not
installed-panel or commercial acceptance.

Source evidence is at `database/model/model.go`, `database/model/nodes.go`,
`database/node_access.go`, `antiabuse/model/model.go`,
`antiabuse/engine/policy.go` and `antiabuse/panel/plan.go` in the refreshed panel
reference. These are native data/enforcement facts, not implemented bot routes.

The fixture-backed panel suite passed 61 cases after this extension. It covers
zero/unavailable locations, unlimited/unknown/finite IP policy, strict numeric
validation, required facts, direct-read identity, refreshed revisions and path
validation. Panel OpenAPI examples are coordinated from the same models; its
conditional schemas independently reject contradictory availability/limit
states. No live panel acceptance is claimed.

<a id="topic-6"></a>

## Contract acceptance

Panel PRs must prove concurrent duplicate commands apply once, changed-payload
replay conflicts, client revisions prevent lost updates, and operation lookup
recovers a response lost after commit. Cover traffic-counter races, disabled
clients, trial conversion, quota resets, stable URLs, owner isolation, partial
node outage and restart recovery. Test the bot adapter against pinned fixtures
and the deployed test-panel version before enabling any paid scenario.

External-source ownership requires its own panel-owned catalog or narrow
source-scoped update API. A raw replacement of `Client.Links` is not accepted.
