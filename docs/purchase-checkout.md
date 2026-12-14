# Qualified purchase reservation

`PurchaseCheckout` connects a reviewed catalog choice to the immutable order
ledger. It performs scoped panel reads and local SQL writes only. It creates no
provider transaction or technical client and is not exposed through Telegram yet.

## Admission before preview

The actor must satisfy the current intake predicate and own a current bound
private navigation source. Its numeric Telegram identity resolves through the
existing customer registry. No username lookup, independent customer registry,
panel description parsing or caller-provided customer reference grants ownership.

The selected offer must be published, its selected period enabled, the commercial
mapping present and the purchase action enabled. An existing customer-wide active
order blocks another preview/reservation across all subscriptions and kinds.
Read the complete selected values and mapping in one SQLite snapshot.

The configured panel identity and selected group are then freshly verified through
the existing capability/group validator. Owner-filtered subscription pages are
read through the proposed scoped API. The reader rejects another owner, repeated
IDs/cursors, excessive pages and ambiguous multiple trials. Exactly one retained
trial is selected for conversion even if disabled or expired; existing paid
subscriptions are not mistaken for trials. Technical credentials and URLs are
unnecessary for this selection.

The panel must advertise `provision` or `convert_trial`, as appropriate. A read-only
integration with no entitlement commands cannot authorize collecting another
payment. There is no administrator-token, SSH or full-client fallback. A separate
pricing port supplies the current customer charge/discount; its pre-discount base
must match the selected period. Missing pricing eligibility is not replaced with
a guessed zero discount.

## Review, reservation and replay

The proposal retains a stable request key, source token, source expiry, complete
local selection, group facts, retained trial and charge. Serialization preserves
these reviewed values across reconstruction. The caller must persist that proposal
through the existing durable form/navigation mechanism before offering confirmation;
this boundary alone is not a new preview database or Telegram form.

Confirmation reads current local eligibility, scoped panel facts and discount
again. Any change requires another review. Before reservation, source ownership,
offer/period values, mapping and action policy are rechecked in the same short
write transaction as the immutable order and customer-wide hold. No network I/O
runs inside that transaction.

An identical saved request returns its original order before current catalog,
panel and price reads. New-sale disablement or later provider unavailability do
not rewrite existing obligations. A changed snapshot with the same key conflicts.
Concurrent confirmation of the same proposal resolves through its saved order;
different proposals still share one active slot. If a concurrent read fails only
after another confirmation committed, only that exact saved request can recover
the result. No guessed success or new order is synthesized.

Current actor permission and customer/source identity remain mandatory. Saved
order replay is not a substitute for provider confirmation or entitlement lookup.
Commercial offer ownership for renewal/change must come from proven order/import
bindings, never inference from a shared technical group. Those flows remain
separate work.

## Delivery state

The first composed checkout/order set passed 56 local cases. The following
checkout/order/catalog/panel-client/pricing set passed 164 cases; the final
expanded checkout/order set passed all 61 cases. These use actual SQLite, bound
navigation sources and controlled scoped read/pricing ports. Cases include
cancelled reads, changed trial kind/discount/group, obsolete and disabled choices,
parallel confirmations and an independent writer during both panel reads.
The panel namespace is not installed on the test host, so no live conformance is
claimed. Provider lifecycle, durable checkout UI, hold release and entitlement
application remain required. Migration 26 is undeployed; applied migrations
1–25 remain immutable. Runtime head `ad4c033` passed all 1,526 Linux CI cases at
94% coverage. Its Sonar analysis has not completed; a missing or queued analysis
does not qualify for merge. Final delivery still requires both exact-head checks
and an OK quality gate with zero unresolved issues.
