# Qualified purchase reservation

[English](purchase-checkout.md) | [Русский](purchase-checkout.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Customer checkout controller](#topic-1)
1. [Admission before preview](#topic-2)
1. [Which card is purchased](#topic-3)
1. [Review, reservation and replay](#topic-4)
1. [Historical checks before runtime integration](#topic-5)
1. [Runtime integration](#topic-6)
<!-- /contents -->

<a id="topic-1"></a>

## Customer checkout controller

The storefront exposes enabled period actions when composed with checkout
services. Selecting a period retains the complete reviewed proposal in the
bot database under the original offer card. The review carries a scoped key,
and confirmation revalidates the current owner, price, group and retained
trial before reservation. Confirmation can use the current review in the same
message while retaining the original offer context. The order card shows and
refreshes the saved order and its provider link when payable. The `/payment`
entry can resume an open order after losing the original message.

The controller uses the existing invoice intent and single-send issuer. A
provider timeout retains the order for reconciliation. The status rendered
after a verified receipt reflects pending access application at this delivery
boundary. The shared runtime connects the existing provider client, native
trial admission and referral pricing. Real merchant validation remains open.

`PurchaseCheckout` connects a reviewed catalog choice to the immutable order
ledger. It performs scoped panel reads and local SQL writes only. It creates no
provider transaction or technical client. Telegram delegates those steps to separate services.

<a id="topic-2"></a>

## Admission before preview

The actor must satisfy the current intake predicate and own a current bound
private navigation source. Its numeric Telegram identity resolves through the
existing customer registry. No username lookup, independent customer registry,
panel description parsing or caller-provided customer reference grants ownership.

The selected offer must be published, its selected period enabled, the commercial
mapping present and the purchase action enabled. An existing customer-wide active
order blocks another preview/reservation across all subscriptions and kinds.
Read the complete selected values and mapping in one SQLite snapshot.

The selected local panel configuration key and exact native group name are
verified through the shared native group reader. No panel integration ID,
capability registry, profile epoch or scoped-subscription endpoint is required.
The immutable result uses native snapshot v2; historical v1 orders remain v1.

A required bot-owned `PurchaseAdmission` port observes the current trial
from the new trial lifecycle and checks native application readiness. It is not
implemented or enabled by the read-only adapter. It must not import old TEST
cards or old issuance history. A retained new trial carries its owner, local
panel key, native client identity and current observation. Another owner or
panel key is rejected. Missing application policy has no permissive default;
native reads alone cannot authorize taking a new payment. There is no SSH or
direct panel database fallback. A separate
pricing port supplies the current customer charge/discount; its pre-discount base
must match the selected period. Missing pricing eligibility is not replaced with
a guessed zero discount.

<a id="topic-3"></a>

## Which card is purchased

Match the issued grant to both native reads, including its expiry. Review
and confirmation use the retention inventory boundary in UTC seconds.
A positive expiry plus the configured days times 86,400 is the first second
outside retention. Zero days ends eligibility exactly at expiry. Recheck
the setting and time inside reservation. A changed observation or a crossed
boundary requires a fresh review.

Inside the window the invoice names the existing trial. A later payment
still converts the exact reviewed card. After the window the invoice names
no existing client. Its separate-purchase evidence records the old trial
fingerprint, expiry and policy. Before creating, check that evidence at
order creation time. The old card may be gone or still present unchanged.
A reused identity, marker mismatch or extended expiry stops the send.
Leave the old trial untouched. Existing orders without this optional field
retain their original canonical snapshot and digest.

<a id="topic-4"></a>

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
Existing access membership for renewal/change comes from current recognized
TGID/PLAN markers, including valid manually created clients, rather than payment
or creation provenance or a shared technical group alone. See [existing access](existing-access.md) and [new trials](new-trials.md) for the corresponding flows.

<a id="topic-5"></a>

## Historical checks before runtime integration

The first composed checkout/order set passed 56 local cases. The following
checkout/order/catalog/panel-client/pricing set passed 164 cases; the final
expanded checkout/order set passed all 61 cases. These use actual SQLite, bound
navigation sources and controlled scoped read/pricing ports. Cases include
cancelled reads, changed trial kind/discount/group, obsolete and disabled choices,
parallel confirmations and an independent writer during both panel reads.
The stopped proposed panel namespace is not an integration target. No live native conformance is
claimed. Provider lifecycle, durable checkout UI, hold release and entitlement
application remain required. Migration 26 is undeployed; applied migrations
1–25 remain immutable. Final PR #59 head `f304b7c` passed all 1,526 Linux CI cases
at 94% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `d9c8523`. Complete commercial and live scoped
panel acceptance remain required.

<a id="topic-6"></a>

## Runtime integration

The test runtime composes checkout only with a configured native adapter,
initialized provider and the observed test bot username. Provider absence
keeps browsing available. No fake invoice or default merchant is substituted.
An empty group can be bound for inspection, but cannot be published or billed.
The application also rejects that destination. A current complete directory
and, for a retained grant, an exact card must agree before commitment.
Local order and trial reservation serialize on the same writer. A pending
grant or unresolved commercial order blocks conflicting intake.

Migration 52 records accepted referral links, policy revisions and ordered
contributions. Migration 69 requires a verified receipt and successful application of the same positive order. The second fact triggers the check, including a late receipt after manual fulfillment. Neither event alone qualifies. There is no retrospective recalculation.
A second order by the same invitee supplies fallback evidence without adding
to the distinct count. Both paused modes stop intake, only one suppresses
existing discounts. Pricing uses validated basis points and integer ceiling
to whole roubles with a one-rouble payment floor. Confirmation rechecks the
effective price inside the reservation transaction. Missing policy fails
closed. Import evidence must be separately authenticated before insertion.
