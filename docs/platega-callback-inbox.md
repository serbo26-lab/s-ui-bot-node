# Durable Platega callback intake

[English](platega-callback-inbox.md) | [Русский](platega-callback-inbox.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Provider contract](#topic-1)
1. [Intake boundary](#topic-2)
1. [Persistence and reconciliation signals](#topic-3)
1. [Runtime and validation](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Provider contract

The provider sends JSON callbacks authenticated with `X-MerchantId` and
`X-Secret` to a public HTTPS endpoint. Successful acceptance is HTTP 200;
duplicate statuses and out-of-order delivery are normal. A transaction can
become confirmed again after a dispute, and different partial refunds have
different refund IDs. Subscription-status callbacks use a subscription UUID
rather than a payment UUID. See the provider's
[callback contract](https://docs.platega.com/колбэки-общая-информация-2499110m0).

The documentation's retry paragraph gives inconsistent attempt counts. Local
reconciliation must not depend on receiving every callback. The general fields
and minimal payload examples also differ about payload presence; missing or
empty payload is retained without guessing an order.

<a id="topic-2"></a>

## Intake boundary

`CallbackInbox.receive` authenticates before JSON parsing, then commits a
normalized event and an independent reconciliation signal in one transaction.
The caller receives acceptance only after commit succeeds. No provider GET,
invoice creation, financial reference, verified receipt or panel operation is
performed during intake. A confirmed callback is still a hint, not proof of money.

The decoder reuses constant-time secret/account checks and bounded strict JSON
parsing. Duplicate members, non-finite amounts, oversized bodies, invalid known
fields and malformed Unicode are rejected with stable redacted errors. JSON
numbers are decoded losslessly. Optional body account claims must agree with the
authenticated account. Unknown fields are discarded, not copied into storage.

Normalized events retain known transaction/refund/subscription metadata without
raw request bodies, headers or secrets. UUID spelling, exact decimal values and
equivalent timezone representations have stable fingerprints. Decimal encoding
does not expand large negative exponents or depend on global arithmetic precision.
Amounts remain informational; expected purchased money must come from the order.

<a id="topic-3"></a>

## Persistence and reconciliation signals

Migration 31 appends immutable callback history and versioned reconciliation
signals. Migrations 1–30 are unchanged. Equivalent events retain their original
identifier and receipt time. Different refund operations remain separate events.
Account namespaces remain independent even if subject UUIDs coincide.
Event lookup and pending batches also filter by the configured merchant; one
account cannot read another account's event or reconciliation signals.

Every authenticated transaction callback, including an equivalent re-delivery,
increments the transaction's requested generation. This does not insert a second
payment receipt. It requests a fresh independent provider read, including when
an earlier confirmed event is re-delivered after a dispute. `SUBSCRIPTION_*`
events are stored but never queued as payment transactions. A recurring payment
with a `subscriptionId` remains a transaction when its status is a payment status.

The worker-facing batch is bounded to 100. Completion is an internal primitive
for a caller-owned transaction after reconciliation; it advances only the
observed generation. A callback arriving during a provider read remains pending.
Slow completions cannot move the completed generation backwards. Queue completion
does not mean terminal non-payment, released hold or applied access.

<a id="topic-4"></a>

## Runtime and validation

This storage component does not install an endpoint or start a worker. The
optional [runtime adapter](payment-runtime.md) enforces method, content type,
exactly one authorization-header value and a streaming body bound, acknowledging
only after the durable result. Financial verification remains an independent
provider read. See the [order lifecycle](paid-order-lifecycle.md) for terminal closure, late payment and access application.

The [independent reconciler](provider-reconciliation.md) adds due times and
fenced claims to this same queue through migration 32. The callback inbox pending
view contains only callback-backed incomplete generations; the reconciler also
claims scheduled invoice reads without callback provenance. HTTP/worker runtime
composition is still separate from these storage and processing boundaries.

Tests use invented accounts and native SQLite. The initial 160-case set passed;
the expanded callback, failure, upgrade, existing recovery/read and startup set
passed 225 cases at 98% component statement/branch coverage. Decoder and codec
coverage reached 100%. Cases include final commit failure, cancellation after
inserts, generation races, preserved operator/payment history, direct schema-30
upgrade and interrupted DDL followed by retry. No deployment, real provider call
or production change occurred. Every change must pass exact-head full CI/Sonar
before merge.

The final 95 callback/failure/upgrade cases passed after adding merchant-scoped
queue and event reads. The cross-merchant rejection was first reproduced with
native SQLite and then corrected without changing the migration.
