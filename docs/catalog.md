# Commercial catalog

[English](catalog.md) | [Русский](catalog.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Native publication follow-on candidate](#topic-1)
1. [Ownership and identities](#topic-2)
1. [Transactions and publication](#topic-3)
1. [Purchased terms and group changes](#topic-4)
1. [Historical implementation order](#topic-5)
1. [Draft repository](#topic-6)
<!-- /contents -->

<a id="topic-1"></a>

## Native publication follow-on candidate

Administrative reads now have a bounded all-state directory and header, so an
offer remains addressable after publication or withdrawal. Both include the
actual draft/hidden/published state and preserve stable keyset order. They reuse
the existing row decoder and one-snapshot period count without loading every
period or description for a directory page. The earlier explicitly draft-only
read/mutation contracts retain their restriction.

The candidate now connects a SQL-backed publication/withdrawal review from the
offer card. Confirmation reuses `CatalogVisibility`, rechecks native group facts
and commits only bot sale state after the current source/revision checks. Cancel,
close, stale/foreign controls and restart retain their existing navigation
semantics. The exact persisted proposal is decoded as JSON so strict native
tuple/time validation is preserved. No new form table or migration is required.

Published and hidden offers now use the same confirmed metadata and period
editors as drafts. Saving checks the reviewed offer revision. A published or
hidden offer must retain an enabled period for renewal. The guard runs in the
same write transaction as the revision, period and form receipt, so a failed
save leaves all three intact. Disabled periods retain their keys and historical
terms. The directory shows the saved group and the enabled/total period count.

Use the arrows on a tariff or period card to move it one place. The card supplies
the adjacent record. Saving checks that neighbor and the current offer revision
in the same transaction. Old lists with equal positions are normalized when
moving through a tie. Record keys, sale state and purchased terms are preserved.

Removal opens an explicit confirmation. Both preview and confirmation check the
bot's order and trial history and read current native clients through the existing
API. Recognized access protects its offer even if expired or disabled. A legacy
client whose period cannot be identified prevents period deletion. Imported offer
aliases retain their historical mapping. A live or hidden offer must keep an
enabled renewal period. Local checks run again in the delete transaction, so an
order created during the panel read still protects its period. Used offers can be
hidden, and used periods can be disabled when another renewal period is available.

The native client read and local commit are separate. A concurrent manual panel
edit after the final observation is outside the bot's transaction. Keep an offer
hidden if administrators are concurrently attaching native clients to it.

Draft bindings use the direct reviewed form. Published and hidden offers
use the separate transfer review, which stores the desired mapping and
per-client progress together. Customer preview and renewal settings are wired.
The earlier hidden draft and independent-period scenarios had dedicated
Telegram acceptance. Recheck the combined service separately.

<a id="topic-2"></a>

## Ownership and identities

The bot owns offers, public names, formatted descriptions, prices, period terms,
sale visibility and ordering. The panel owns the referenced access group, its
locations/IP limits, credentials and enforcement. A public offer name is not a
panel group name. The bot selects an existing panel group; it does not create
or edit groups or node configuration.

Offers and periods have independent stable commercial keys. There is no base
period or derived additional period. Changing a title or display order does not
change either key. Start new offers as hidden drafts. Draft persistence must not
publish a tariff or trigger a technical operation implicitly.

Store paid periods as integer RUB minor units with an explicit scale of two, at least 100 kopecks.
Enforce this floor at creation, editing, enablement, publication and sale.
Do not use binary floating-point prices. Period terms contain positive duration,
explicit finite/unlimited quota and explicit reset policy. Days, price and quota
are independently configured. Unlimited quota does not expose automatic reset
settings. Descriptions retain native entities in SQL using the shared codec.
First-install resources do not overwrite existing catalog content.

<a id="topic-3"></a>

## Transactions and publication

Read an offer and its ordered periods in one local snapshot. Administrative
edits require an expected revision, and concurrent changes conflict rather than
overwrite each other. Period insertion and the parent revision change belong
to the same transaction. Failed insertion must leave neither a partial period
nor an advanced revision. Stable keys are unique and never silently replaced.

Publication requires a [ready group](catalog-publication.md) with at least
one enabled node, compatible membership and an enabled period priced at least one ruble. Fix any enabled period below the floor before publication.
Read the panel outside the local write transaction. Verify the offer revision
and unchanged group reference again when committing. Checkout must independently recheck current eligibility. A missing
or failed panel read is an unavailable source, never a zero limit or a valid
publication proof. The native group reader uses existing group, node-membership
and IP-configuration GET operations. Its projection retains actual location
count and effective IP policy; a failed installed route is unavailable, not an
invented zero. Installed group/IP conformance remains unresolved; a rejected
integration namespace is not the deployment target.

Hidden offers remain serviceable for their existing subscriptions. They are
unavailable as new purchases or plan-change targets. Disabled periods cannot
start new acquisitions. Removing a used offer/period or its last renewable
period requires the complete usage guards; draft-only operations must not expose
an unsafe generic deletion or group-reassignment path ahead of those guards.

<a id="topic-4"></a>

## Purchased terms and group changes

Orders snapshot price, duration, quota and reset terms before provider creation.
Later catalog edits cannot rewrite an invoice or an already-paid entitlement.
Current public title/description may change independently. Preview does not
create an order or contact a payment provider.

The offer card in the administration menu opens a read-only preview with the
stored public title and rich description and the currently enabled periods in
catalog order. Costs, durations, quotas and reset intervals come from each
period's stored terms. Group location counts and IP limits come from a fresh
read of the bound native group. An unavailable group read leaves those two
values unknown while the commercial terms remain visible. Refresh and page
changes read the current data again. Back returns to the offer card. This preview
is available while drafting or reviewing an offer and has no payment controls.

The purchase-menu label and `/catalog` open the storefront. It lists published
offers mapped to the configured native panel with at least one enabled period.
It uses the same term presentation as the administrative preview. Each card is
rechecked against the current purchase switch, publication state and mapping.
Older demonstration callbacks open the current storefront. Order reservation and
provider checkout remain separate from this read-only flow.

Changing an existing offer's panel group is a separate confirmed reconciliation
operation. It targets every proven subscription of that commercial offer,
including disabled/expired access, and preserves identity, URLs, expiry, enable,
paid quota/reset and counters. It must not move unrelated clients that happen
to share the old group. Report partial propagation honestly and resume toward
the offer's one current group mapping. An older paid invoice must not restore
the superseded group. The transfer worker issues a single-client
bulk edit only where available preservation semantics suffice. Any demonstrated
missing API exposure must call existing panel logic; it cannot introduce new
panel behavior. A reduced-client full save is not a preservation workaround.

For new trials use the lowest total public price of at least one ruble among enabled
periods of saleable offers, before personal discounts. Catalog order resolves
price ties. Applying a changed basis to existing unconverted trials preserves
their expiry, identity, URLs and consumed traffic, and never enables expired
trials or changes paid clients. It requires its own confirmed panel operation.

<a id="topic-5"></a>

## Historical implementation order

Implement transactional hidden drafts and independent period values first.
Then add verified panel-group selection, publication, safe usage guards and
the administrative catalog/preview UI through the existing input/navigation
components. Complete customer purchase/renewal/change scenarios with immutable
orders and the verified panel operation contract. Do not treat a draft-only
repository or fixture-backed panel client as a finished sales feature.

<a id="topic-6"></a>

## Draft repository

`CatalogDrafts` creates and reads hidden drafts, edits their metadata, and adds
or edits independent periods. Every edit requires the parent revision. Periods
also retain their own revision; changing one does not recompute the others.
Draft-only methods reject live hidden/published offers rather than bypassing
their future usage and reconciliation guards. There is no publication, removal,
group reassignment or remote side effect in this boundary.

Candidate schema 17 uses strict SQLite types, explicit RUB/scale-two price
columns and quota/reset consistency constraints. It creates no offers on
installation. Keys accept only bounded lowercase identifiers; numeric values
are bounded by SQLite integer storage, with application/target limits still
required before publication or order creation. Unlimited quota is explicit
null, not a guessed zero. Automatic reset requires a positive interval and
finite quota. Updated timestamps do not move backwards after a clock correction.

The focused catalog, schema-16 upgrade, identity, WAL and pending-screen set
passed 74 cases. Tests cover duplicate creation, concurrent revision conflicts,
rollback after insertion failure, missing edits, independent period values,
formatted/empty content, invalid prices/policies, rejection of live-offer edits
and idempotent migration. Existing identity, content tombstones, support history
and pending screen ownership survive upgrade. Code revision `d29bfeb` passed all
931 CI tests at 95% coverage, SonarCloud, an OK gate and zero unresolved findings.
That PR verified the draft-storage boundary. PR #38 subsequently added the
administrative metadata interface and deployed schemas 17–18 after an online
backup. Its actual Telegram acceptance is in [catalog-editing.md](catalog-editing.md).
The independent period editor is documented in [catalog-periods.md](catalog-periods.md).

The next binding use case is described in
[catalog-group-binding.md](catalog-group-binding.md). The first preview and read-port checks
were local. The original scoped API proposal was retired. The current
[selection interface](catalog-group-interface.md) uses native routes.
Check the current acceptance register for deployment evidence. Confirming a draft's
commercial mapping never changes technical clients or publishes it.

The next local publication boundary is described in
[catalog-publication.md](catalog-publication.md). It shares offer decoding and
selected-group verification with the existing draft/binding features. Visibility
changes preserve independent terms and mappings; they do not enable checkout or
technical entitlement operations ahead of their verified application boundaries.
