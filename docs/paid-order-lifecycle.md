# Provider closure and late payment obligations

[English](paid-order-lifecycle.md) | [Русский](paid-order-lifecycle.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Financial facts](#topic-1)
1. [Independently verified unpaid closure](#topic-2)
1. [Admission and concurrency](#topic-3)
1. [Storage and deployment](#topic-4)
1. [Historical verification of obligations](#topic-5)
1. [Service authorization in the integrated candidate](#topic-6)
<!-- /contents -->

Several replacement invoices for the same reviewed target can each receive a verified payment. The worker follows acknowledged applications in reverse observation order until it reaches the reviewed card. It verifies every receipt, plan, stable identity, quota mode and uninterrupted counter transition inside the claim transaction. An incomplete chain, disputed payment or stale observation requires fresh evidence. Only the outstanding order may issue a new command.

**Receipt and access correction.** A verified receipt alone never proves delivery. Schema 69 checks referral eligibility after both matching payment and successful application. An authorized manual grant on a positive order can activate service. It remains separate from cash. A later receipt can qualify that same order once, without a second panel edit. A full refund removes that contribution. A partial refund leaves it in place. See [renewal safety](settlement-and-renewal.md) before retrying.

See [settlement checks and interrupted renewals](settlement-and-renewal.md)
for conflicting totals, dispute holds, late payments and cycle recovery.

<a id="topic-1"></a>

## Financial facts

Provider observations, unpaid closure, verified money and entitlement application
are separate facts. A closed checkout cannot erase a later verified payment.
Receipt insertion atomically creates one immutable `PaidObligation`, whose stable
panel-operation identity is the existing order ID. Re-delivery, operator recovery
and later provider polling retain that identity and the purchased snapshot.

The shared financial read includes the checked obligation alongside the original
creation result, receipt, closure and independent/human observations. Money wins
over historical checkout closure. Missing or inconsistent obligation storage is
an integrity error; it never becomes permission to bill again.

The integrated purchase and existing-access workers consume eligible
obligations and persist separate application evidence. A review entry remains
unresolved until the technical outcome is proved. No generic clear, delete
or mark-applied operation is provided. Live sales remain outside acceptance.

<a id="topic-2"></a>

## Independently verified unpaid closure

The [Platega cancellation contract](https://docs.platega.com/canceled-40029713e0)
defines `CANCELED` for an unsuccessful payment, including refusal and expired
checkout, and explicitly permits a later `CONFIRMED`. The implemented closure
rule uses that documented status. Unknown strings, including `FAILED` and
`EXPIRED`, remain observations without release permission; they are not silently
treated as documented aliases.

Only the independent provider worker closes such an invoice. In one fenced
write transaction it validates the immutable reference and order, records the
matched GET observation, inserts closure with that observation's identity,
deletes only the matching order/customer hold and finishes its queue generation.
Verified money already present prevents a new unpaid closure.

The provider observation ID is the claim token. Native insert guards require its
merchant/transaction/reference, matched amount and payload, `CANCELED` status,
current lease and captured generation. A newer callback received during GET
prevents closure even when that older GET reports cancellation. The newer
generation remains due for a fresh read. Callback bodies, elapsed time and
advisory URL expiry cannot release a hold.

Provider closure has no fabricated administrator. Its actor is null and its
immutable provider-read reference is required. Owner-requested local closure
retains its distinct actor and proof rules. Historical provider proof is checked
when read, even if a newer provider observation is valid or money arrives later.

A fresh verified cancellation can also close a historical order whose old hold
is missing or replaced. It records new checked evidence; absence of the hold is
not its proof. Deleting the matching old hold affects no newer sibling. Repeated
closure retains the first immutable evidence instead of rewriting history.

Manual recovery keeps its actual administrator checks and observation. Confirmed
money enrolls through the same receipt trigger. A manual negative observation
does not bypass the independent worker's generation and fencing requirements.

<a id="topic-3"></a>

## Admission and concurrency

| Current facts | Result |
| --- | --- |
| Pending, unknown or mismatched provider result | Retain unresolved order; no new invoice |
| Current verified `CANCELED`, no money and no newer signal | Record unpaid closure; release only its hold |
| Negative GET overtaken by a callback generation | Retain hold and reconcile the newer generation |
| Late verified money after closure | Preserve closure and receipt; enroll one application obligation |
| Already verified money followed by cancellation/dispute | Retain money and its unresolved obligation |
| Verified full refund, no recorded native claim | Close service as refunded before issuance and release this order's hold |
| Verified full refund and a definitively rejected native claim | Close service as refunded before issuance, regardless of which result arrived first |
| Full refund with an acknowledged or uncertain claim | Reconcile the original request and its recorded outcome before resolving service |

Migration 61 records a terminal outcome in `refunded_before_service`. The
receipt, obligation, original invoice, any closure and the refund evidence
remain available in history. Migration 61 backfilled eligible receipts once.
It required a matching full refund and no committed send intent in the same
SQLite transaction. Migration 63 also allows a verified full refund to settle
an unapplied claim with a recorded rejection. An unknown outcome cannot
establish rejection.

The shared admission view and SQL guards allow a fresh order and invoice
without reopening the old order.
Workers cannot select or claim the settled service. A claim that wins the
race still blocks new billing until resolved. Never retry a possibly sent
command or classify an ambiguous send as an unissued refund. Check exact
native state, then use the existing correction rules for a proven application.

Order reservation, qualified purchase admission, invoice preparation and the
final create claim share the financial admission check. Missing hold alone is
insufficient: another unclosed order or unresolved paid rights blocks creation.
Native hold/create-claim guards enforce the same rule. Other customers remain
independent. Existing source replay returns its history rather than creating a
new order.

If late money commits before the replacement's create claim, sending is blocked
and its prepared request remains unsent. If the replacement already committed
its claim, retain its authorized provider result. There is no safe assumption
that it was never sent. Both invoices and any later receipts remain recoverable;
neither is discarded and no newer hold is deleted. Network calls remain outside
SQL writers.

For a verified purchase with no retained trial target, the application service
loads the current native group binding and the immutable purchased terms. It
commits one send claim before using the existing native client create operation.
The saved target includes a random client name and the normal TGID and period
markers. Only a separate native read of the exact matching card records applied
access. A crash or timeout leaves the claim available for read-only recovery.
If the card cannot be confirmed, the paid obligation remains open for review.
After a send claim, the hold remains until the application is proved or a
verified full refund settles a definitively rejected claim. Panel commit,
node propagation, notification and referral effects remain independent.

A purchase that names a retained trial uses the same durable claim and the
native client bulk edit. The service revalidates the bot-issued grant, client
identity and reviewed marker before sending. The panel retains its stored
configuration and links, and receives zero current counters to start the paid
period through its usual reset. The bot checks the same client ID, creation time
and name, the complete paid terms and the transferred lifetime counters on
readback. A different or missing trial stays unresolved.

With `panel.conditional_client_writes` enabled on a compatible panel, the
adapter reads the existing client and revision through `GET clientForSave`.
It submits the checked revision with `POST saveClientIfCurrent` for the
`editbulk` action. The panel compares the revision inside its write transaction.
A mismatch returns HTTP 412 and rejects the edit. The ordinary `POST save`
route has no revision check. New client creation uses that route in both modes.
Neither mode makes the panel change atomic with payment or bot database
updates. Both require [native readback](panel-contract.md#writes-and-recovery).

The bot starts the purchase worker when both payment and panel runtimes are
configured. It scans persisted funded native purchases in bounded batches,
including receipts written before a restart. An unconfirmed write is moved to
review and excluded from unattended retries. A reviewed operation can be checked
again through native reads. Customer invoice creation, renewal and tariff changes
remain separate parts of the commercial implementation.

<a id="topic-4"></a>

## Storage and deployment

Migration 34 appends paid-obligation storage and rebuilds closure storage while
preserving schema-33 owner closures. It backfills application identities from
existing verified receipts. It neither closes old canceled observations nor
applies access or starts jobs. Migrations 1–33 are unchanged.

Migration 49 adds native application state and updates the bot's admission
triggers to recognize a proven application. It keeps existing orders, holds,
receipts, and migration checksums through version 48. It infers no application
from an existing receipt and performs no panel write.

On the designated test panel, a disposable client with seeded traffic and no
listeners or node assignments was converted using the real native bulk edit.
The client ID, technical name, configuration, links, inbounds and remark matched
before and after. The panel moved current counters into lifetime totals and
started the paid period at zero. The test removed the disposable client and
verified its absence. This exercise did not verify node propagation or a
payment-provider transaction.

At that checkpoint the dedicated test service ran revision `1443494`, schema 32, with
payment configuration absent. Neither migration 33 nor 34 was deployed then. Production
and the panel installation are untouched. The bounded HTTP/worker lifecycle is
described in [payment-runtime.md](payment-runtime.md).

<a id="topic-5"></a>

## Historical verification of obligations

The composed native SQL set passed 270 cases across the new lifecycle, proof and
admission guards, schema-33 upgrade, existing financial reads, recovery, claim
races, checkout, immutable orders and local closure. Closure and paid-obligation
modules reached 100% statement and branch coverage. Fixtures use invented
identities and synthetic provider evidence only.

After the shared admission check and its native guards were extracted into
their order-domain modules, the final 109-case focused set also passed with
100% admission, closure and obligation statement/branch coverage.

Cases include callback-during-GET, late money before/after a new create claim,
two preserved paid invoices, native admission bypass attempts, immutable proof,
failed obligation enrollment, rollback after hold-release failure, historical
proof corruption and interrupted migration after dropping the old closure table.
Final-head CI/Sonar and complete commercial/application acceptance remain required.

<a id="topic-6"></a>

## Service authorization in the integrated candidate

Migration 53 preserves each previous application and its proof, with a new
foreign key to the immutable order. A trigger checks the union of separately
authorized manual fulfillment and receipt-backed obligations before a native
claim. Both use the same order ID. Billing fences check receipts directly so
a damaged obligation table cannot silently release an unpaid right. A manual
decision records the administrator and timestamp, cannot synthesize money,
and suppresses further invoice creation. A later receipt attaches to the
same order. Never manually fulfill an order while invoice creation has an
unknown outcome. Eligibility requires a positive native purchase or an
explicitly reviewed positive renewal or change, with no receipt, adjustment,
previous manual authorization or application. Free changes follow their own
confirmed path.

A proven application enqueues a delivery notice in the same commit and records
the observed end for a matching converted trial unless an earlier ending was
already established. A bounded worker freezes the SQL text and private card
action via the shared Telegram delivery ledger. A failed or ambiguous send
cannot repeat the entitlement or reopen payment. Use the job outcome for
delivery investigation. The worker checks the owner, active notice and
absence of a confirmed full reversal on selection and again before send.
A full refund suppresses pending delivery even across restarts. A previously
sent message cannot be recalled by this mechanism. Staff adjustment alerts
also require a current administrator and the matching adjustment reference.
Never reset a native or Telegram send claim.

### Adjustment evidence and reporting

Migration 56 stores matched GET observations of disputes and refund changes by
order. Callback fields alone authorize nothing. Require a previous receipt, the
same exact charge and a cumulative refundedAmount in RUB. A strictly partial
amount with PARTIALLY_REFUNDED books only its positive increment. CHARGEBACKED
must account for the entire verified charge including any buyer fee. Missing,
excessive, regressive and inconsistent values require reconciliation. Keep
the original receipt and previous verified amounts. Verify this optional wire
field and cumulative semantics with the authorized merchant before live use.

An exact full adjustment blocks an unsent application claim and reverses the
corresponding referral contribution. Other contributions remain eligible.
Independent private alerts use the shared delivery ledger. The access correction
itself needs a review wherever the affected right or preservation is uncertain.
The summary uses order principal for receipts and confirmed cumulative deltas for
refunds. It counts by observation date and excludes configured administrators.
Refreshed cards read local evidence. Manual authorizations never generate cash.

### Staff operations

Use the payment register for a 15-row newest-first page or open it from a
customer profile. Search by numeric Telegram ID or use # or № followed by the full 32-digit hexadecimal order ID, its first eight digits or a positive decimal order number (up to 19 digits). Check all prefix matches. Archive matching is exact. The filters are independent. Fulfillment,
money and adjustments can overlap. Use the event history to distinguish
invoice creation from service delivery, manual authorization and verified cash.

Refresh only rereads SQL. Check payment requests a durable, rate-limited GET.
For an ambiguous creation, use the transaction UUID obtained independently
from the merchant. The read must match the immutable order and merchant before
it can register a reference. Never create a replacement invoice.

The register offers retry only for an unapplied native order with a verified
payment receipt. The callback rechecks eligibility against the current order.
Once a native claim exists, recovery only rereads the stored target. Workers
continue to process approved manual fulfillment and confirmed free changes
under their own authorizations. Neither authorization alone enables retry
from the register.

An unsent invoice may be abandoned after confirmation. The
decision stores the actual administrator separately from the owner. Created
provider invoices require independent cancellation evidence. Late payments
retain their original order identity. There is no provider refund command.

### Proven entitlement corrections

Migration 60 records reduced before and after images in the bot database.
They exclude VPN configuration and links. The corrections worker reads only
independently verified full adjustments with an applied entitlement, newest
native contribution first. An exclusive durable claim authorizes at most one
native edit. Recovery only reads the target. An exact reversal disables a sole
acquisition without deleting it. A reversible final renewal or change restores
the preceding expiry, group, description, enable flag and quota with current
traffic preserved. Subtracting a cycle as if it were prepaid volume is unsafe.

Automatic correction requires an acknowledged original application. The
worker declines ambiguous cases including subsequent rights, unrecognized
ownership, a missing required before image, unverified group mapping, active
maintenance, a reset during renewal or change, lost usage or conflicting state.
The same [existing-client write rules](existing-access.md#native-boundary)
apply to corrections. Two zero counters prevent a preservation edit on the
ordinary route. A revision-checked edit can preserve a verified zero pair.
The worker records a correction as complete only after an acknowledged edit
and matching readback.

Inspect the staff order and alert. Compare current access, paid rights,
reviewed terms and the native result privately before an authorized manual
correction. Do not retry a claimed effect by clearing SQL state. This code
does not initiate provider refunds.
