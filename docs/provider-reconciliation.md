# Independent provider reconciliation

[English](provider-reconciliation.md) | [Русский](provider-reconciliation.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Responsibilities](#topic-1)
1. [Claims and provider reads](#topic-2)
1. [Atomic financial outcome](#topic-3)
1. [Scheduling and failures](#topic-4)
1. [Historical validation of the queue and schema 32](#topic-5)
<!-- /contents -->

<a id="topic-1"></a>

## Responsibilities

`ProviderReconciler` reads existing Platega transactions and records checked
financial facts. It performs no invoice POST, entitlement command, refund,
referral effect or Telegram notification. The same mechanism processes
callback-driven work and scheduled polls when no callback arrives. No worker or
HTTP endpoint starts implicitly; runtime composition remains separate.

The lifecycle extension can record a proven unpaid closure and release only its
matching hold. It requires a current independent `CANCELED` read without verified
money or a newer callback generation. Paid application remains separate.

A provider reference is enrolled atomically when inserted, using the native
`payment_reference_monitor` trigger. Migration 32 also enrolls existing references.
It generalizes the existing callback signal table rather than creating another
queue. Callback provenance is nullable for independently issued references.
Existing callbacks, requested/completed generations and financial history remain.
Migrations 1–31 are unchanged.

<a id="topic-2"></a>

## Claims and provider reads

An explicit short transaction claims one due row for the configured merchant,
with a random token and a 120-second lease. It commits before provider I/O.
An active claim prevents another processor from sending the same read. A restart
can reclaim an expired lease. A superseded token cannot write financial facts or
complete the newer owner's work. Cancellation propagates and leaves the durable
claim available for expiry recovery.

GET runs without a SQL writer. All account/job/resource reads remain scoped to
the configured merchant. The returned transaction/account IDs must match the
claim. A known reference supplies its immutable expected order. For a lost create
response, only the authenticated GET's exact new-order payload can locate the
stored order/customer and claimed frozen request. Unclaimed intents, unknown
orders and contradictory existing references cannot be adopted. Callback money,
payload hints, usernames and current catalog terms never become expectations.

The operator recovery and provider recovery paths share frozen-attempt lookup,
strict correlation, buyer-fee verification and reference/receipt storage. Automatic
reconciliation does not impersonate an administrator. Operator authorization is
still enforced on the separate human entry point.

<a id="topic-3"></a>

## Atomic financial outcome

After the read, a short write transaction checks current claim ownership and
the frozen target again. It binds the immutable reference, records independently
confirmed money, appends the provider observation and advances work progress
atomically. Interrupted writes roll back all new financial and observation rows.
The earlier committed claim remains available for recovery.

Confirmed money uses `verify_payment`; other statuses are correlated observations,
not paid receipts. Original checkout URLs and creation phases are retained.
The shared money writer checks identity and purchased amount against its reference.
Later pending, disputed or failed reads cannot erase existing money. Even a
later transport error returns known verified money when it can be read safely.

Provider observations have their own immutable provenance, checked JSON hash,
order/transaction foreign keys and commit sequence. They do not create fictional
human recovery records. The common owner-scoped financial read includes the last
provider attempt separately from the last operator recovery. It verifies the
observation against the immutable reference before exposing financial truth.

<a id="topic-4"></a>

## Scheduling and failures

Successful reads schedule another independent poll: pending/unknown states after
one minute, terminal-negative/dispute/refund states after one hour, and confirmed
states after six hours. These intervals describe reconciliation frequency, not
payment finality or permission to apply access.

Failures retain the pending generation and retry with exponential delay from
10 seconds to one hour. Unknown orders, verification conflicts and local integrity
failures retain stable diagnostic codes instead of being acknowledged and forgotten.
Raw provider bodies, arbitrary exception messages and credentials are not stored
as diagnostics. Unexpected local database/programming failures propagate; they
are not disguised as successful processing.

A callback received during GET advances the requested generation without changing
the current claim. Completion advances only the captured generation, leaving the
newer signal pending. Callbacks wake a long scheduled poll while preserving a
five-second minimum spacing after the previous completed read. An expired checkout URL or an arbitrary negative status cannot release the order hold.

The [lifecycle extension](paid-order-lifecycle.md) permits release only for a
current independently matched `CANCELED` without money or a newer callback
generation. Other observations retain the barrier. Verified money atomically
enrolls a separate durable application obligation and survives later negatives.

<a id="topic-5"></a>

## Historical validation of the queue and schema 32

Validation uses invented data, native SQLite and the actual HTTP adapter with
mocked responses. It covers payment without callbacks, lost-create recovery,
strict identity/amount/fee checks, merchant isolation, independent writers during
GET, parallel processors, restart/cancellation, superseded claims, fresh-signal
races, atomic interruption, preserved money, common financial reads and direct
schema-31 upgrade with rollback after dropping the old queue.

The initial 82 predecessor regressions, 30 new core cases and 99-case composed
set passed. The expanded 212-case native reconciliation, race, failure, HTTP,
upgrade, financial-read, evidence, human-recovery, callback, customer and startup
set passed at 97% component statement/branch coverage. Queue, frozen-attempt
lookup and common financial reads reached 100% in that run. Existing money and
operator history survived the direct upgrade; interrupted queue replacement
restored its old rows and guards before retry.

The accepted test runtime is revision `1443494`, schema 32. Its configured payment
runtime remains disabled. Isolated native Linux acceptance uses a separate
synthetic database, local HTTP and mocked provider responses, with no live
provider request. See [payment-runtime.md](payment-runtime.md).
The optional [runtime adapter](payment-runtime.md) provides worker lifecycle and
bounded callback HTTP intake. Its test-host acceptance, terminal closure and
late-payment policy, serialized panel application, reversals, referrals and full
commercial UI acceptance remain required. Every change must pass exact-head CI
and Sonar.
