# Panel integration contract

Status: proposed v1, not implemented in the panel. Existing API evidence is
pinned to S-UI Node commit `5aceb1610d0f6bca046bdb979c07fdcb5b5ff604`.
Refresh that baseline before implementing a panel PR.

The reference was refreshed on 2026-12-13 to `1104c59`. Its intervening change
updates documentation only; the inspected API code remains source-identical to
the pinned evidence above. The bot
read adapter is built against the proposed fixtures in
`tests/fixtures/panel/v1.json`; it is not connected to the existing test panel.
It does not use administrator tokens or legacy client endpoints.

Panel [PR #41](https://github.com/serbo26-lab/s-ui-node/pull/41) contains a
reviewable read OpenAPI proposal, synthetic examples, static checks and the
required entitlement acceptance boundary. It remains open and does not
implement endpoints or authorize a panel deployment. The minimum read schema
matches this adapter; lifetime traffic, effective IP statistics and assigned
location count/group presentation still need coordinated read-model additions
before complete user subscription/catalog screens are accepted.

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

## Proposed integration namespace

Use `<webPath>/apiv2/bot/v1`. A dedicated integration token is restricted to
the bot namespace and its own customer bindings. HTTP status and a stable
error code describe failures; human-readable error messages are not parsed.

| Method and path | Contract |
| --- | --- |
| `GET /capabilities` | Contract version, supported commands, link formats and limits |
| `GET /access-profiles` | Paginated panel-managed technical profile references |
| `GET /customers/{customer_ref}/subscriptions` | Owner-filtered cursor pagination |
| `GET /subscriptions/{id}` | Revision, access state, totals, reset state and URLs |
| `POST /operations` | Atomic, idempotent entitlement command |
| `GET /operations/{operation_id}` | Durable outcome after timeout or restart |

`customer_ref` is a stable bot-owned customer ID. A controlled import can bind
legacy clients after confirming TGID ownership; a displayed description is not
long-term authorization. Binding namespace and ownership are enforced server-side.

## Entitlement commands

Each command includes `operation_id`, `customer_ref`, `kind`, an immutable
external order reference and typed arguments. Use the same `operation_id` for
every retry. The server stores its canonical request hash and committed result
in the same transaction as the client change. Identical replay returns that
result. Reusing the ID with different arguments returns `operation_conflict`.

Supported kinds are `provision`, `convert_trial`, `renew`, `change_plan` and
`revoke_payment_effect`. Profile migration is a separate administrative command.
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

## Operation result

The result separates `committed` from technical propagation:

- `operation_state`: `pending`, `committed`, `rejected`;
- `access_state`: `pending`, `applied`, `degraded`;
- `subscription_id`, `revision`, `applied_at` and safe subscription projection;
- stable error code and retryability when rejected;
- correlated reconciliation target when access is not fully propagated.

Panel workers reuse native reconciliation. The bot reads this status; it does
not inspect every node or reconstruct server configuration.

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
`commands`, `link_formats` and `max_page_size` in the range 1..100. The bot checks
the configured panel identity before further reads. An unsupported contract
fails before any customer request.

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

## Contract acceptance

Panel PRs must prove concurrent duplicate commands apply once, changed-payload
replay conflicts, client revisions prevent lost updates, and operation lookup
recovers a response lost after commit. Cover traffic-counter races, disabled
clients, trial conversion, quota resets, stable URLs, owner isolation, partial
node outage and restart recovery. Test the bot adapter against pinned fixtures
and the deployed test-panel version before enabling any paid scenario.

External-source ownership requires its own panel-owned catalog or narrow
source-scoped update API. A raw replacement of `Client.Links` is not accepted.
