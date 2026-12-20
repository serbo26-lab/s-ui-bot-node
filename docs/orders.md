# Immutable commercial orders

[English](orders.md) | [Русский](orders.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Snapshot and identity](#topic-1)
1. [Global creation gate](#topic-2)
1. [Admission and authorization](#topic-3)
1. [Historical delivery state](#topic-4)
<!-- /contents -->

Panel-target caveat, 2026-12-15: the historical v1 snapshot includes
references/revision fences from the rejected integration proposal. This schema
description is implementation history, not proof that native S-UI provides
those fields. Do not edit historical snapshot bytes/hashes or applied migration
definitions to hide the mismatch. The compatible v2 representation below
retains existing order terms. See
[the API reassessment](panel-api-reassessment.md). The domain ledger is not
authorized for live commercial use by this component documentation.

An order records the exact purchased conditions before an invoice is created.
It is a commercial fact, separate from a provider transaction, money receipt,
technical entitlement operation and notification. A later catalog change cannot
rewrite its selected duration, price, quota, reset policy or discount.

<a id="topic-1"></a>

## Snapshot and identity

Migration 26 adds an append-only order ledger. The versioned snapshot stores
commercial offer/period keys and revisions, public metadata with native entities,
independent period terms, charge before discount, discount, panel/group identity
and reviewed group revision. An existing subscription target includes its own
reviewed revision. Purchase can preserve a trial target; renewal/change require
an existing target. No credentials or subscription URLs are stored here.

New native targets use snapshot version 2. They contain a local panel
configuration key, the exact native group name and a reviewed-content hash.
An existing target requires its native numeric client ID, exact name and
observed-content hash together. These observations are not server-issued
identities, monotonic revisions, compare-and-write tokens or application proof.
Purchase/renewal/change conditions and strict financial checks are shared by
both versions. Stored v1 records are decoded as v1 without conversion. No
database migration is required to retain v2 JSON in the existing order ledger.

The focused v2/order set passed 52 cases. Existing provider-evidence regressions
also passed during the composed check. A separate comparison with accepted
source confirmed identical canonical bytes and hashes for all three v1 order
kinds and identical checksums for migrations 1–34. The new representation is
not itself native checkout, trial conversion, paid application or live acceptance.

Amounts use strict integer RUB minor units with scale two. Booleans, floats,
numeric strings, negative amounts and values beyond SQLite storage are rejected.
Discount cannot exceed the original charge. Purchase and renewal charge the
selected period before discount; a tariff-change quote records its independently
calculated charge, including an explicit free change. Provider buyer fees are
not part of this merchant charge or silently inferred from it.

Canonical JSON and its hash are stored together. Decode validates the hash and
the corresponding indexed kind, amount and selected keys. SQL triggers prohibit
updating or deleting the purchased order row. Provider status and application
progress live in separate records and leave the snapshot intact.
Foreign keys preserve the customer identity and used catalog period. This is
history retention, not permission to display another customer's order.

<a id="topic-2"></a>

## Global creation gate

Order reservation runs under `BEGIN IMMEDIATE`. A customer-scoped source request
key returns the original order when its complete snapshot is identical. Reusing
that key with different values raises a conflict. The replay check precedes
current action configuration, so disabling new sales cannot discard an already
created obligation or turn its replay into a new order.

For a new source, the current purchase/renewal/change flag is checked in that same
transaction. The order and its one customer-wide active hold are then inserted
together. Purchase, renewal of any subscription and tariff change share that
hold. Parallel sources cannot reserve two active invoice slots by selecting
different subscriptions or order kinds. Another customer has an independent
hold. Failure or cancellation rolls back both the order and hold.

The immutable order record is retained after invoice closure or completion.
The payment/application lifecycle must control releasing the hold, preserve late
confirmed payments and block new creation while an unresolved application needs
attention. This boundary intentionally exposes no generic hold-removal operation.
Paid recovery must not depend on occupying a new invoice slot or rewriting the
original purchased snapshot.

<a id="topic-3"></a>

## Admission and authorization

`OrderLedger` is a storage boundary. It grants no Telegram role, subscription
ownership, permission to charge money or verified panel availability. The [checkout use case](purchase-checkout.md) must first verify the current actor/customer binding, current
catalog/period eligibility, hidden-offer renewal rules, fresh panel ownership and
group facts, trial conversion and any price/discount calculation. Expected local
revisions must be checked again inside the reservation transaction. The exposed
transaction-local store permits those checks and reservation to commit together.

Telegram checkout and existing-access reviews call the ledger. Separate
services issue and verify invoices and apply proven obligations to the
native panel. The ledger alone cannot prove technical delivery.

<a id="topic-4"></a>

## Historical delivery state

Migration 26 is undeployed. Applied migrations 1–25 remain immutable. The focused
order, customer, WAL, feature-policy and publication set passed 130 cases. Tests
use invented identities, real SQLite and controlled local failures. Ruff and
strict mypy passed across 308 source files. PR #57 final head `6f832cb` passed
all 1,479 Linux CI cases at 94% coverage, both required checks and an OK Sonar
quality gate with zero unresolved issues. It merged at `c920d49`. Remaining
checkout/payment/application work is recorded in status.md.

The first qualified purchase boundary is described in
[purchase-checkout.md](purchase-checkout.md). It verifies current local selection,
owner-scoped trial discovery, advertised entitlement capability and a reviewed
customer charge before using this ledger. That initial implementation was a controlled read-port workflow, with no live provider or Telegram exposure.
