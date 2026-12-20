# Settlement checks and interrupted renewals

[English](settlement-and-renewal.md) | [Русский](settlement-and-renewal.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Provider totals](#topic-1)
1. [Disputes and adjustments](#topic-2)
1. [Independently paid renewals](#topic-3)
1. [Periodic reset during checkout](#topic-4)
1. [Repeatable checks](#topic-5)
<!-- /contents -->

Several replacement invoices for the same reviewed target can each receive a verified payment. The worker follows acknowledged applications in reverse observation order until it reaches the reviewed card. It verifies every receipt, plan, stable identity, quota mode and uninterrupted counter transition inside the claim transaction. An incomplete chain, disputed payment or stale observation requires fresh evidence. Only the outstanding order may issue a new command.

A fully reversed renewal drops out of this history only after the panel confirms the correction. A refund receipt alone cannot establish that the earlier entitlement has been restored. Any remaining steps must still match the current card. This also covers a fresh review after an earlier renewal. The panel, group policy and client identity must match, and each applied state must lead to the next recorded state. An intervening manual change to the expiry breaks that proof.

A return to an earlier card value cannot erase an intervening application from the ledger. Even when the review and the grant have identical timestamps, only a confirmed matching final state can be skipped.

**Cycle check in the revised pair.** An unchanged manual suspension can span a scheduled reset. To activate it for a paid renewal require a proven rollover, matching totals and schedule, and no new usage while off. An enabled card that became disabled needs reconciliation. A disabled card that remained disabled cannot reveal a repeated administrative decision from its flag alone. Use conditional revisions and compare the panel event history when the order of events is uncertain.

<a id="topic-1"></a>

## Provider totals

Provider callbacks schedule an independent transaction read. That read must
match the local merchant, transaction ID, order payload, RUB currency and
frozen amount. The same checks apply to staff recovery. Optional fields on
the provider response can strengthen or contradict that evidence.

| Observation | Result |
| --- | --- |
| CONFIRMED with no optional totals | Apply the [exact charge and commission checks](platega-verification.md). |
| CONFIRMED with paidAmount | Require equality with the gross amount. |
| CONFIRMED with pendingAmount or refundedAmount | Require zero for each supplied value. |
| Positive buyer commission with comissionType 0 | Require commission on top of the order price, including the narrow verified SBPQR rounding exception. |
| CANCELED with a positive paid or refunded amount | Reject the contradictory observation and retain the hold. |
| CANCELED while a dispute or uncertain refund is open | Retain the hold and reconcile. |

A rejected amount produces a verification conflict. It cannot establish a
receipt or release an unpaid invoice. A later consistent confirmation can
still establish genuine money. Existing receipts remain immutable.

<a id="topic-2"></a>

## Disputes and adjustments

An authenticated GET can report a dispute or chargeback before the bot has
ever seen the original confirmed payment. Recovery observations and scheduled
reads retain separate provenance. The bot checks both sources, including
individual correlated GETs that share one deduplicated adjustment. A later
confirmation records the money and obligation without clearing an unresolved
dispute. The staff Problems filter includes open cases before receipt and after delivery.
The latter also remain in Applied and show both facts on the order card.

New service requires a check before panel preflight and another under the
writer lock that commits the send claim. A pending review also suspends
manual authorization and hides checkout and new service actions. An existing
claim remains eligible for its usual read-only reconciliation. A dispute by
itself never revokes existing rights.

A cumulative partial refund supported by a matching receipt can clarify an
earlier partial with missing evidence, even if the verified total has not
changed. Migration 68 preserves changes of assessment against the original
booking and a fresh matched read. Repeated staff recovery of a partial
status suspends new service again until a strictly later verified amount.
The order card and timeline reflect the time of the recheck. The recovery
record retains the operator without exposing that identity on the card.
The original recovery observation remains unchanged. The Problems filter
and service gate follow the reconciliation read sequence. Rechecks do not
add another refund or monetary alert. An older unresolved assessment still
needs a fresh provider read after upgrade. A verified partial leaves service
and referral credit intact. It cannot settle an earlier dispute or chargeback. A verified full
refund closes a demonstrably unserved order or enters the existing
[correction process](paid-order-lifecycle.md#proven-entitlement-corrections).
When the provider cannot establish a final result, review the independent
merchant record and order events. Never clear a claim, replay a native write
or infer that a later CONFIRMED status resolves the dispute.

<a id="topic-3"></a>

## Independently paid renewals

A canceled invoice can receive a late payment after the customer has already
obtained a replacement. Preserve each order ID and receipt. When both orders
refer to the same original client, the service worker checks the latest native
effect under the same transaction that will claim the next edit.

The original before image must match the reviewed client fingerprint. The
intervening renewal needs its own positive command acknowledgment, exact
readback, matching customer, panel, group, technical identity and tariff.
Neither a reset, a pending correction nor a conflicting financial observation
can supply that proof. Current usage may increase. Lifetime totals must agree.
A stale read taken before the peer committed cannot consume a second claim.

The two prices and durations stay frozen independently. Ordinary finite quotas
add their own purchased amounts. Unlimited renewals preserve usage. Cyclic
renewals require the same quota and interval. Different modes, changes of
owner, manual technical edits, unacknowledged writes or ambiguous predecessors
require review. A full refund of the final reversible renewal restores its own
before image. A refund of an earlier renewal cannot remove the later right.

<a id="topic-4"></a>

## Periodic reset during checkout

The reviewed state for a cyclic renewal now includes the original enable flag
and a lower bound for each lifetime counter after a reset. Traffic may grow
between review and confirmation. A native reset that occurs before dispatch
must have carried the observed usage into lifetime totals. The next reset
must equal a plausible panel job time plus the existing interval. Reconstruct
the earlier stable fingerprint using the original date and enable flag.
Reject mismatched identity, quota, schedule or ownership.

When the native job has already advanced the cycle, preserve current usage
and the new reset date. If the date is still due, check `usageCycleOpen` on
the detailed card. When true, preserve current usage and advance the date.
The statistics writer or a later manual reset already opened the period.
Otherwise submit one native rollover with `scheduledReset` equal to the old
deadline. This keeps delayed node traffic tied to the usage period.
Deploy the matching panel first. Old versions may ignore the deadline. At zero current traffic the ordinary
API cannot safely express preservation. An issued obligation remains pending
until a safe observation is available. The conditional API can preserve a
verified zero pair. Operational deployments should enable that API only after
confirming the panel version and revision checks.

New cycle evidence lives in the bot's existing review JSON. Old orders keep
their original snapshots and claims. Older reviews without counter evidence
cannot authorize the new recovery of an already-due or re-enabled cycle.
Use a matched application and database snapshot for rollback and preserve any
new payment records separately for reconciliation.

<a id="topic-5"></a>

## Repeatable checks

Run the offline checks with synthetic Telegram actors and provider responses.

```sh
uv run --no-sync pytest -q tests/test_settlement.py tests/test_late_renewals.py
```

[The native harness](cloud-acceptance.md) uses disposable HTTPS panels for
both API profiles. The expiry of a separate short-lived synthetic card lets
the panel run its ordinary reset pass during a paid renewal. The test also
covers two independently verified invoices and validates current and lifetime
traffic, quota, expiry, enable and links after worker reconstruction.

```sh
SUI_TEST_BINARY=/absolute/path/to/sui SUI_TEST_CONDITIONAL=1 \
  uv run --no-sync pytest -v tests/stand/test_renewal_settlement.py
```

These checks use a synthetic provider and disposable client identities.
They provide no live merchant or Telegram acceptance evidence.
