# Panel integration boundary

[English](panel-contract.md) | [Русский](panel-contract.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Native database and responsibility](#topic-1)
1. [Existing authenticated API](#topic-2)
1. [Membership and current ownership](#topic-3)
1. [Writes and recovery](#topic-4)
1. [API extension rule](#topic-5)
1. [Acceptance](#topic-6)
<!-- /contents -->

Connect failures, connect timeouts and pool timeouts retain the retryable application code `connection_unavailable`. Their [operational events](operations.md) distinguish the three causes. A response timeout can follow a committed write. Do not retry a command on the strength of a diagnostic alone.

**Access state.** The browser card can echo its previous state with a checked base. The bot uses `editbulk`. Do not copy the browser’s `enableExplicit` convention into a technical patch. See the [API table](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.md#topic-2). Use the corrected panel with the bot. Both bulk paths accept `preserveTraffic`. Omit an unchanged `enable` on technical edits. Explicit false is an administrative suspension. Only a native quota pause can be lifted by a reset while unexpired. Older ambiguous disabled records stay off for operator review. The pause marker belongs to panel storage and is absent from the API. Ordinary reads and writes can race. Prefer verified conditional writes, especially for concurrent edits and preservation of two zero counters.

The native contract was selected on 2026-12-15. Panel `c0737ea0` includes [conditional writes](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/conditional-client-api.md). Bot `1cfbc205` still requires explicit `panel.conditional_client_writes` to use them. Verify installed capabilities, actual-copy migration and the complete application path separately. Source and CI evidence cannot replace these scenarios.

The earlier storage-backed proposal is rejected as the integration baseline.
See the [PR-by-PR reassessment](panel-api-reassessment.md) and its explicit
guarantee limits. The [old contract](history/panel-contract-rejected-proposal.md)
is retained as historical design evidence only. Panel PRs #41–#45 and dependent
bot PR #76 are closed without merge or deployment. Their
[final disposition](panel-pr-disposition.md) identifies the native replacements.

<a id="topic-1"></a>

## Native database and responsibility

Use the existing panel database without bot-specific schema changes, including
tables, columns, indexes, views or triggers. Do not enroll clients, rewrite
descriptions, regenerate credentials or require a binding CLI during import.
Preserve native client ID, exact Name, current access and subscription URLs.

The bot database owns customers, catalog, orders, financial and source evidence,
attempts, scheduling, referrals, support and notification state. The panel owns
its native clients, credentials, rendering, assignments, enforcement and
technical reconciliation. Do not introduce a second ownership, revision,
integration, order or restriction registry in the panel.

<a id="topic-2"></a>

## Existing authenticated API

Use the configured native API base with the existing `Token` authentication and
`success/msg/obj` envelope. HTTP 200 alone does not establish success. Current
native tokens have administrator scope; this proposal does not claim independent
least-privilege integration credentials. Keep credentials and full cards on the
backend and enforce the Telegram actor and current owner at every action.

The source inventory in [the reassessment](panel-api-reassessment.md#existing-api-first)
covers client list/detail, groups, assignments, native IP configuration/status,
traffic history, settings, create/edit/delete and reset operations. Use those
operations first. A reduced client list does not contain all full-card fields.
Unknown or unavailable data is not zero.

The adapter must bound transport and response size, preserve exact numeric and
time semantics, reject invalid envelopes, redact secrets and revalidate the
actual target. The original native API has no general paid-operation lookup,
per-client monotonic revision or atomic conditional client write. Do not expose
the old proposed capabilities as if the installed panel implemented them.

For a selected subscription, the bot requests the existing client IP status
with one client ID. A row is usable only if the panel returned that exact
client and identified a resolved policy. The current native client card is then
read again to establish ownership and ensure that the identity and group seen
in the initial list still match. A known zero limit means unlimited while IP
control is enabled. A disabled module is shown as disabled. A zero active count
is shown only when the panel actually reports a complete count. An unavailable
or mismatched IP observation leaves those fields unknown while the subscription
card remains readable.

Telegram proxy metadata is bot-owned. Its visibility check uses the existing
native client-list observation and recognized commercial/new-trial ownership.
There is no identified native Telegram-proxy metadata operation to wrap, and this
function introduces no panel API, proxy installer or infrastructure control.

External-source input does not imply permission to issue a full native edit for
only links. Submitted zero counters can invoke normal reset behavior, and
concurrent manual edits cannot be fenced by a bot-only lock. Only the
[conditional API](external-sources.md#existing-native-api-and-preservation-limit)
can enable source application. The bot uses `GET clientForSave` and
`POST saveClientIfCurrent` with action `links`. HTTP 412 discards the stale
proposal. Both subscription validation and delivery require exact private
approval for resolution by the panel.

<a id="topic-3"></a>

## Membership and current ownership

Current ownership comes from the existing unambiguous numeric `TGID` marker in
`desc`. Usernames and a known-customer directory entry are insufficient. Keep the
agreed `PLAN`, `PERIOD`, `PERIOD_DAYS` and `TEST` conventions; not every older
record is required to contain every optional/newer marker.

The matching rule deliberately accepts manually created clients whose
TGID and commercial markers match the bot's catalog. Such access is managed on
the same terms as bought access; there is no creation-origin classification or
payment-history gate. A TGID without recognized commercial markers, an empty
description or a malformed/contradictory identity is excluded. Check current
metadata again before disclosure or action. Normal paid-access participation
does not manufacture a receipt or a referral-qualifying payment.

Old trial accesses and old trial issuance history are not imported into the new
trial system. They do not populate the new issuance history. Any client that still carries the TGID, including an old trial, blocks first issuance until the [eligibility checks](new-trials.md) succeed. Do not delete the old panel
records during migration. The new trial flow owns only its new issuance facts.

<a id="topic-4"></a>

## Writes and recovery

Use normal native operations for approved client field changes. Commercial
period/price selection and financial evidence remain in the bot. A full client
save is not a partial update: preserve unrelated identity, links, assignments,
traffic and reset fields, and use only the correct native reset semantics.
Existing `editbulk` intentionally restores stored Config/Links. A full edit with two zero counters and no `preserveTraffic: true` can request a native reset. Follow the actual operation,
not an assumed generic JSON patch.

The bot can serialize its own writes and durably retain request, before/target
state and observed result. It cannot turn a panel write and a bot receipt into
one transaction. A lost reply can remain ambiguous, especially with concurrent
panel edits or unmatched restores. Readback proves current state, not the cause
or unique historical application of a paid order. Keep such money/work visible
for reconciliation rather than silently granting another period.

A rejected precondition (HTTP 412), a failed preflight or failure to obtain
a connection leaves the edit unapplied. A lost response after dispatch leaves
its effect unknown. The bot stores that distinction across restarts. Matching
state can restore a current service observation, while automatic correction
requires an acknowledged application. A full verified refund can settle a
definitively rejected command in either arrival order.

The ordinary `POST save` route can commit a client change before assembling
its response. Older panels may even return HTTP 200 with `success=false`
when a subsequent refresh fails. Treat this as unknown, regardless of
diagnostic text. A success with `msg=saved_refresh_required` and
`obj={"reloadRequired":true}` acknowledges the commit. Neither response
replaces fresh, exact readback. The conditional route has no post-commit
refresh and retains its separate rejection contract. Incomplete envelopes
on either write route leave the result unknown.

No universal exactly-once, ABA detection, independent authorization scope,
disable-reason or complete physical-delivery guarantee is inferred from the
native client fields. The [guarantee table](panel-api-reassessment.md#guarantees-under-an-unchanged-panel)
states the exact limits. They are not exceptions authorizing new panel state.

<a id="topic-5"></a>

## API extension rule

External Subscription validation already exists as `POST subConvert` with the
normal `link` form field. The bot uses that native parser and retains only a
bounded outbound count, not returned credentials. A read-only test-stand probe
confirmed panel-side loopback fetching. It neither edits a client nor fills the
separate links-write preservation gap. No extra panel method is needed for this
conversion. See [the source boundary](external-sources.md).

For each missing exposure, identify the existing native functionality and the
specific service call first. A minimal method may expose that capability while
preserving normal behavior. Do not add a new paid command engine, registry,
worker, reset policy or enforcement feature under the label of an API wrapper.
Changes to the panel remain PR-only and require panel-owner handling; this work
does not merge or deploy them.

<a id="topic-6"></a>

## Acceptance

The next evidence must come from an untouched isolated copy of the current panel
database with the existing bot data imported automatically. First startup and
reads must create no panel schema objects, need no per-client registration and
preserve client metadata. Verify marker-based visibility and unmatched-desc
exclusion with reconciliation counts. A later permitted renewal may change only its approved
native fields through the normal API. Verify preservation and ambiguous recovery
without replacing the panel's native behavior. No such rehearsal is claimed by
the source-only architecture review.
