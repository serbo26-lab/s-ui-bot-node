# Financial order reads

[English](financial-order-reads.md) | [Русский](financial-order-reads.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Financial knowledge](#topic-1)
1. [Invariants and limits](#topic-2)
1. [Historical repository checks](#topic-3)
<!-- /contents -->

`FinancialOrders` is an internal owner-scoped repository for a single commercial
order or the owner's active hold. Authorization adapters must resolve the real
customer before calling it; a supplied customer reference is not authorization.
It performs no HTTP, writes, invoice creation, recovery or panel application.

The snapshot also includes the last independent provider attempt, separate from
the last human operator recovery. A provider failure retains any existing paid
receipt. Matched provider observations must agree with the reference's owner-bound
order and expected identity/charge before they become displayed facts.

An optional local `closure` is read in the same snapshot. It proves an owned
order was closed before a create claim; it is separate from financial knowledge.
`NOT_REQUESTED` and hold absence alone grant no invoice action. See
[local-order-closure.md](local-order-closure.md).

Provider-backed closures retain independently checked historical GET evidence.
Verified receipts include a checked application `obligation` with the stable
order-based operation identity. Its absence or inconsistent receipt time is an
integrity failure. A historical closure never overrides verified money. See
[paid-order-lifecycle.md](paid-order-lifecycle.md).

One explicit read transaction combines the immutable order, optional original
creation intent, payment reference, latest committed recovery observation,
verified receipt and current hold. It reuses the established integrity-checking
decoders. Another connection can commit during the read without producing a
mixture of old creation facts and newly committed money.

<a id="topic-1"></a>

## Financial knowledge

The read model describes knowledge rather than an application state machine:

| Value | Meaning |
| --- | --- |
| `no_charge` | The purchased charge is zero; no verified provider money is implied |
| `not_requested` | No committed external attempt or known transaction exists |
| `outcome_unknown` | A creation attempt was claimed, but no transaction reference is known |
| `transaction_known` | An immutable provider reference exists; confirmed money is absent |
| `money_verified` | An immutable independently verified money receipt exists |

Receipt evidence takes precedence over the historical creation phase. A recovered
paid transaction therefore remains `money_verified` even when its original
create response was lost. A later dispute is visible as a separate observation
and does not erase the original payment. A known canceled or failed transaction
is still `transaction_known`; this does not authorize a replacement invoice.

The latest recovery observation means the latest locally committed observation,
not an authoritative current provider status or a guaranteed provider event
ordering. Ordinary verification can record money without a recovery observation.
The original checkout URL is available only through the original creation result;
no recovered URL is invented. None of these fields grants a payment action.

<a id="topic-2"></a>

## Invariants and limits

The original creation request must match the reference's transaction, merchant,
payload and purchased amount when both exist. Recovered observations must match
that reference as well. Damaged hashes, mismatched identities or purchased values
are rejected instead of displayed as financial truth. Aggregates omit private
fields from their representations.

Hold presence is an independent fact. Its absence does not prove non-payment,
successful access application or a completed order. The repository has no hold
release path. Terminal closure, late payment, entitlement application and user
notification require explicit durable business transitions.

The owner and staff payment screens, reconciliation and admission use this
model. Roles and customer scoping are checked outside a bare record lookup.

<a id="topic-3"></a>

## Historical repository checks

Tests use native SQL
with invented fixtures and compose actual invoice/recovery/verification services,
including an independent writer between the initial and subsequent reads.
Those tests preceded the integrated financial UI and callback worker.

All 122 composed read/order/recovery/evidence tests passed locally. The read
component had 100% statement/branch coverage. Cases include all five knowledge
values, ordinary and recovered payments, restart, later disputes, owner isolation,
corrupted identities and an independent writer committing during a read snapshot.
Ruff and strict mypy passed. After clarifying one test assertion, all 19 focused
read cases passed again. Final PR #66 head `7399429` passed all 1,927 Linux CI
cases at 95% coverage, both required checks and an OK Sonar quality gate with zero
unresolved findings. It merged at `987ace2`. No runtime or panel deployment occurred.
