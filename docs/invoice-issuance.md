# Durable Platega invoice issuance

[English](invoice-issuance.md) | [Русский](invoice-issuance.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Ownership and frozen request](#topic-1)
1. [Send boundary](#topic-2)
1. [Failure and recovery](#topic-3)
1. [Persistence and delivery](#topic-4)
1. [Historical issuance checks](#topic-5)
<!-- /contents -->

<a id="topic-1"></a>

## Ownership and frozen request

The issuance service operates on an already qualified commercial order. It is an
internal application boundary, not a Telegram handler or permission check.
Checkout admission must establish the actor, customer ownership, purchased terms
and required panel capabilities before it calls this component.

Preparation resolves the existing customer's numeric Telegram identity and the
checked immutable order. It freezes the provider account, amount, order payload,
SQL-rendered description, return URLs and exact JSON request bytes. Repeating
preparation with the same values returns the original intent and time. Different
values conflict. Reopening an existing invoice should read that intent rather
than render a new request from current catalog or copy values.

One order has one creation intent. The existing customer-wide order hold remains
in place across purchase, renewal and tariff change. An already registered payment
reference prevents preparation or claiming of another invoice for that order.
Zero-charge orders require a separate non-provider application basis.

<a id="topic-2"></a>

## Send boundary

| Phase | Meaning | Repeated issue call |
| --- | --- | --- |
| `prepared` | No create call has been admitted | May atomically claim once |
| `requested` | The claim committed; a call may have happened | Requires reconciliation; never sends again |
| `unknown` | Provider or result-persistence outcome is unresolved | Requires reconciliation; never sends again |
| `issued` | Result and provider reference committed together | Returns the stored result |

The claim checks the current new-action feature flag and active unbound order
under `BEGIN IMMEDIATE`, then commits before contacting the creator port.
Disabling a new action before the claim prevents the call. A later policy change
does not discard an admitted call, issued invoice or financial obligation.
Provider I/O holds no SQL write transaction.

Only the caller that committed the claim invokes the creator. A crash even before
the actual send does not prove that no external invoice exists. There is no
automatic retry, lease expiry or return to `prepared` after a claim. This protects
against duplicate invoices when the provider supplies no create idempotency key.

A valid create result and its financial reference are stored in the same SQL
transaction. The actual protected checkout URL is written explicitly; redacted
diagnostic serialization is never used for persistence. Exact replay preserves
the original result and time. A different transaction, URL or result conflicts.
Composite foreign keys prevent using another order's provider transaction.

<a id="topic-3"></a>

## Failure and recovery

Cancellation propagates. The committed `requested` phase still prevents a second
send after restart. A provider failure or malformed success records `unknown`.
A failed result transaction rolls back both the result and financial reference,
then records uncertainty when possible. If even that diagnostic write fails,
the durable claim remains sufficient to block another send. Public failures do
not retain the provider exception, payload or URL.

Blindly supplying a UUID cannot complete an `unknown` intent. A separate verified
recovery flow must inspect a real provider transaction against the frozen
merchant, payload, currency and amount before establishing its outcome. That
flow belongs to the separate [recovery component](payment-recovery.md). There is
no hold-release path here.
Elapsed time or an expired checkout link cannot establish terminal non-payment.

A create response saying `CONFIRMED` still records no money receipt and applies
no access. Independent payment verification and entitlement/application recovery
remain separate facts. New-sale disablement does not erase existing obligations.

<a id="topic-4"></a>

## Persistence and delivery

Migration 28 appends the intent table, immutable-request and transition guards,
and the composite reference key. Existing order and payment migrations are not
rewritten. Readback checks the stored request hash, exact wire bytes and its
customer/order correspondence. Request version 1 is explicit; a future request
format change must preserve a reader for previously stored versions rather than
silently regenerate their bodies.

The creator is a controlled port. Its [HTTP adapter](platega-create-transport.md)
is connected to checkout and the provider recovery path. See
[payment runtime](payment-runtime.md) and [candidate audit](final-audit.md)
for configuration and the remaining real-merchant boundary.

<a id="topic-5"></a>

## Historical issuance checks

The initial intent/evidence/order set passed 115 local cases. The expanded
intent/evidence/order/checkout/WAL/cancellation/customer set passed all 179 cases,
with 98.31% statement/branch coverage of the issuance component. After separating
SQL invariants and provider orchestration into two suites sharing one fixture,
all 49 issuance cases passed again. Ruff, strict mypy across 336 source files and
the repository-data guard pass. These are native SQLite and controlled-port
checks with invented data; own exact-head CI and Sonar are still required.

Final PR #63 head `57dede1` passed all 1,795 Linux CI cases at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `df5ef6c`. No live commercial acceptance is claimed.
