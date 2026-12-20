# Durable payment evidence

[English](payment-evidence.md) | [Русский](payment-evidence.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Invariants](#topic-1)
1. [Verification](#topic-2)
1. [Scope and evidence](#topic-3)
1. [Historical evidence checks](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Invariants

The immutable order describes purchased terms. A provider reference identifies
one external payment for that order. A verified receipt records confirmed money.
None of these facts means that technical access was applied or a user notified.

`PaymentEvidenceLedger.register` is an internal registration boundary for a
trusted creation result, not a Telegram command or payment-creation API. It
requires the current owner's active order and a positive purchased charge. It
generates the new-order payload from the immutable order ID. Provider transaction
identity is globally unique; one order cannot acquire a replacement identity.
Exact replay returns the original registration, including its creation time.
Changing transaction or merchant conflicts rather than overwriting either.

Registration does not make an external request. The [issuer](invoice-issuance.md) and [recovery path](payment-recovery.md) handle durable creation intent and an unknown result before registration in checkout. An unknown create result cannot be made safe
by calling `register` with a guessed ID or sending another create request.
Existing legacy payment payloads require a separately controlled migration.

<a id="topic-2"></a>

## Verification

The ledger resolves the requested owner's stored reference and validates the
order's canonical snapshot and indexed values. It reads the provider outside a
SQL write transaction, then applies the shared strict verification boundary.
Only independently verified money is inserted in a short atomic transaction.
No callback body supplies the expected identity, amount or payload.

Receipt fields retain order amount, received amount, customer fee and rounding
separately. Parallel identical confirmations produce one receipt. Restart and
repeat verification preserve the original verification time. Different later
financial evidence conflicts rather than modifying the original receipt.

Disabling new sales does not invalidate issued references or confirmed money.
Late confirmations do not depend on current catalog prices. Pending, canceled,
unknown and disputed observations cannot insert a receipt. Provider failure and
cancellation leave the reference and global order hold unchanged. A later
dispute does not delete the original money record; reversal decisions require
separate durable effects and must not subtract unrelated purchased rights.

Both reference and receipt tables reject updates and deletes. SQL constraints
retain the receipt's amount decomposition. Readback also compares purchased
amount with the checked order snapshot. A damaged indexed order amount or
receipt cannot silently become new expected money.

<a id="topic-3"></a>

## Scope and evidence

Migration 27 appends these tables without modifying migrations 1–26.
Initialize through the current [service schema](service.md).
There is no hold-release path, entitlement command, refund executor, provider
create method or Telegram entry in this component. It does not claim invoice or
technical-application lifecycle completion.

<a id="topic-4"></a>

## Historical evidence checks

The initial combined native SQL/order/provider set passed 181 local cases.
Additional order-column and receipt-corruption cases bring the final focused
SQL/order set to 70 passing cases. Cases include concurrent registration and
confirmation, restart, late money, owner isolation, transaction-ID reuse,
read-time independent SQL writes, failed insert rollback, cancellation and
direct schema-26 upgrade. All identities and provider evidence are invented.
The current-base evidence/order/checkout/WAL/cancellation set passed all 106 cases.
The customer and predecessor-schema regression set passed all 24 cases.
Final PR #61 head `28be8df` passed all 1,676 Linux CI cases at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `206f94f`. No deployment or full commercial acceptance is claimed.
