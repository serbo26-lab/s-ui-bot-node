# Recovery of an existing provider transaction

[English](payment-recovery.md) | [Русский](payment-recovery.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Boundary](#topic-1)
1. [Read and commit](#topic-2)
1. [Lost responses](#topic-3)
1. [Historical checks for the original recovery component](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Boundary

`PaymentRecovery` reconciles a claimed invoice attempt with an existing Platega
transaction. It does not create invoices, release commercial holds, apply access,
refund money or deploy anything. Its explicit administrator predicate is checked
before lookup and again inside the final write transaction. Customer bans and
new-sale switches are not admission conditions for this existing-money operation.
The staff payment record offers recovery for an unknown create outcome when
the provider is configured. It uses shared text input, the exact actor and
the selected order. A successful lookup never authorizes a second invoice.

An operator supplies the transaction UUID and the intended owner-bound order.
The service rejects a prepared but unclaimed intent, a missing intent, a wrong
owner and any different existing transaction reference. It loads the immutable
create request, checks its integrity and customer/order correspondence, and uses
its merchant, payload and purchased amount as the expected values. Current
catalog values, usernames and submitted provider values are not expectations.

<a id="topic-2"></a>

## Read and commit

One authenticated provider GET runs outside a SQL writer. Shared correlation
checks the exact transaction, merchant, payload, RUB currency and charge. The
existing narrowly established buyer-fee rule is shared with payment verification;
there is no amount tolerance. A correlated transaction has a separate type from
`VerifiedPayment`. Pending, failed, canceled, unknown and disputed statuses are
observations, not accepted money.

Only `CONFIRMED` passes the existing `verify_payment` function. One
`BEGIN IMMEDIATE` transaction then rechecks the current administrator and frozen
intent, binds the immutable reference, appends the observation and, if confirmed,
records verified money. An exception rolls all new facts back. A competing
different reference cannot replace the original. Provider I/O is never repeated
inside that transaction.

Migration 30 appends `payment_recovery_observations`, with an order/transaction
foreign key, immutable update/delete guards and semantic-evidence deduplication.
Equivalent observations replay their original identifier, actor and timestamp
after a restart or concurrent recovery. Status changes append observations.
Existing verified money survives later pending or disputed observations. A new
confirmed observation with conflicting money cannot rewrite the original receipt.
No account credentials, raw provider body or checkout URL is stored in this table.

<a id="topic-3"></a>

## Lost responses

A verification error has no trusted order identifier in the provider
observation. The staff review filter joins the stored merchant and transaction
reference to the latest decisive read. A transport error alone cannot create
or clear a mismatch. A successful correlated read clears the conflict.
Only verified financial evidence or an explicit existing authorization can
fund fulfillment. Scheduled readback checks never submit another panel write
for an existing claim.

Provider GET does not promise the original checkout URL. Recovery therefore does
not fabricate a `CreatedInvoice`, rewrite the creation phase or return a guessed
link. An original requested/unknown attempt remains historical evidence of the
lost response; its recovered reference, observations and money are distinct
financial facts. An existing issued result is retained unchanged. The issuer
continues to refuse a second POST for every already claimed attempt.

The [financial read model](financial-order-reads.md) combines these facts independently of the raw creation phase. Time elapsed, advisory expiry
and even a terminal-unpaid observation do not release the global hold here.
Terminal closure, late confirmations, serialized entitlement application and
reversals require their own durable transitions before commercial acceptance.

<a id="topic-4"></a>

## Historical checks for the original recovery component

Tests use invented identities and provider responses with native SQLite. They
cover strict correlation, authorization withdrawal, concurrent recovery, restart,
preserved issued results and money, independent writers during actual HTTP GET,
transport uncertainty, immutable history, interrupted writes and a direct
schema-29 upgrade. Migrations 1–29 are unchanged. No real payment call, test-host
deployment or production access is performed by these tests.

Full financial UI, callback inbox, terminal closure, late-payment processing,
panel application and end-to-end commercial acceptance remain pending. The
verified goal percentage does not increase for this component alone.

The initial focused recovery/verification/evidence/issuance/upgrade set passed
191 local cases. An expanded 154-case recovery, interruption, HTTP, migration,
customer and startup set passed at 97% component statement/branch coverage;
shared provider verification reached 100% in that run. Own exact-head CI and
Sonar remain required before merging.

Final PR #65 head `15793ad` passed all 1,908 Linux CI cases at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved findings.
It merged at `2869bbf`. The runtime remains unchanged; no live commercial
acceptance is claimed.
