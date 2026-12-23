# Closing an order before invoice creation

[English](local-order-closure.md) | [Русский](local-order-closure.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Scope](#topic-1)
1. [One transaction](#topic-2)
1. [Reading and migration](#topic-3)
1. [Historical closure checks](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Scope

`LocalOrderClosure.abandon` closes a positive-charge order only when the bot can
prove that its provider-create request has never been claimed. It does not
cancel a provider invoice, declare non-payment, refund money or revoke access.
It performs no HTTP request or panel command.

The caller supplies the authenticated actor's Telegram ID and order ID. The
shared registry lookup resolves the customer; the order must belong to that
customer. A username or caller-nominated customer reference cannot establish
ownership. Unknown actors and another owner's orders are equally unavailable.

The integrated staff action uses the selected order, a separate confirmation
and fresh administrator authorization. Migration 57 records the acting staff
member. It enables no timed abandonment. The separate customer path uses `close_invoice`. An unsent invoice may close under the same proof checks. With a provider reference, either actor can explicitly close an unpaid invoice.
Migration 71 releases that order's hold and removes it from unpaid admission
checks. Existing unpaid dismissals are released during upgrade, except where
settlement or service evidence requires review. The provider reference remains
available for [reconciliation](paid-order-lifecycle.md). A late receipt restores
the original service obligation without consuming a replacement hold.

After commit, Telegram cleanup targets only active private checkout and payment
detail cards belonging to the owner and order. The bot tries to delete each card,
then remove the keyboard when deletion is rejected. Expired contexts, copied
links and messages outside Telegram's control may remain. An ordinary screen
close never dismisses an invoice.
The owner-only primitive above is distinct from this audited staff path.

<a id="topic-2"></a>

## One transaction

Owner resolution, replay, state checks, immutable closure insertion and release
of exactly that order's hold share `BEGIN IMMEDIATE`.

- An order without a creation intent, or with an unclaimed `prepared` intent,
  can close when it still owns its hold and has no provider reference.
- Requested, unknown or issued creation cannot use this path. Elapsed time and
  advisory checkout expiry do not change this rule.
- Every provider reference blocks local closure, including pending and verified
  payments. Free orders require a separate application policy.
- A missing hold is not evidence of an earlier successful cancellation.
- Replay returns the original closure, preserving a newer order's hold. Current
  new-sales policy cannot discard that saved result.

The order, purchased terms and frozen request remain intact. Failure or
cancellation before commit rolls back closure and hold deletion together.
Concurrent closure and create claim serialize: closure wins before a send is
authorized, or the claim wins and local closure is rejected. Another customer
remains independent.

The issuer checks its active hold before claiming a prepared intent. Schema 33
also forbids a later native create-claim transition for a closed order. Closures
are immutable; their insert guard checks owner, positive charge, creation time,
hold, reference absence and unclaimed creation. Migration closes nothing and
releases no holds automatically.

<a id="topic-3"></a>

## Reading and migration

The shared owner-scoped financial read adds `closure` separately from money,
creation and hold facts. `NOT_REQUESTED` remains financial knowledge, not invoice
permission. Interfaces must read closure rather than infer it from hold absence.
Verified money is never fabricated, discarded or rewritten. The payment-reference
writer is not weakened to adopt an unrelated transaction for an unclaimed order.

Migration 33 appends storage; applied definitions 1–32 are unchanged. Direct
schema-32 upgrade preserves orders, holds, references, receipts and reconciliation
signals. Interrupted migration rolls back DDL and its version before retry.
For the complete schema and initialization order see [service](service.md).

Legacy import must not label a possibly sent invoice `prepared`. Proof relies
on the durable single-send creation contract. Provider-terminal closure, late
money, paid obligations, recovery admission and successful-application hold
release are covered in [the lifecycle guide](paid-order-lifecycle.md).

<a id="topic-4"></a>

## Historical closure checks

The composed native SQL set passed 150 cases across closure, financial reads,
checkout, orders, predecessor upgrade, customer migration and WAL recovery.
The final 38 focused cases also passed after strengthening the schema-32 fixture
with verified money. Closure modules and the shared actor-reference store reached
100% statement and branch coverage in both runs.

Cases cover strict ownership, action policy, frozen requests, newer-hold-safe
replay, parallel closure, create-claim races, SQL guards, immutable history,
uncertain/payment states, commit failure, cancellation, corrupted stored facts
and interrupted upgrade. Fixtures and provider evidence are invented. Full
final-head CI/Sonar and future interface acceptance remain required.
