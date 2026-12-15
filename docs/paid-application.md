# Paid application journal

This component is in development. Its migration 35 is unaccepted and undeployed.
It is not connected to checkout, Telegram handlers or the runtime worker. The
installed test panel and production service have not been changed.

The current scope is one initial paid renewal attempt against its original
quoted revision. Reviewed retries, explained revision rebasing and complete
commercial acceptance remain required before this boundary can be enabled.

## Responsibility

The `applications` module maps an actual verified receipt and paid obligation to
one panel business operation. Terms come exclusively from the immutable paid
snapshot. The catalog is not read again during preparation or recovery. The
operation identity is the original order identity, not a new identity generated
after a timeout. The paid-snapshot v1 codec and migrations 1–34 remain unchanged.

The panel owns quota arithmetic, reset scheduling, access controls and physical
delivery. The bot verifies installation, owner, subscription, order, operation,
business hash, exact request hash, selected attempt and execution fence. A
committed effect must report the requested traffic action. The bot does not
calculate an alternative native entitlement or overwrite a full native client.

## Stored facts

| Record | Purpose |
| --- | --- |
| Intention | Original order, snapshot fingerprint and canonical business command |
| Attempt | Exact canonical request and original quote/profile fences |
| Decision | Immutable correlated panel result; later delivery observations append facts |
| Commitment | Reference to a checked committed attempt and its native effect |
| Settlement | Financially eligible completion, independently retained from the commitment |
| Work | Mutable due time, transport ownership and scheduling action |
| Claim | Immutable transport action, exact attempt, generation and lease |
| Subscription lane | Persistent serialization of unresolved work for one panel/subscription |

Native SQL guards reject identity replacement, historical updates/deletion,
settlement without committed proof, queue success without a commitment and a
reset from recovery to a fresh send. Restoring an intention without its attempt
or active work without its required lane is an integrity failure. Missing rows
are not reconstructed as new send permission.

## Preparation and transport

Preparation reads the actual order, money and obligation in one `BEGIN IMMEDIATE`
transaction. It checks the quoted owner, paid kind, profile and access revision,
then persists the intention, exact attempt and initial work atomically. Import,
migration and object construction perform no network requests or access changes.
Historical paid orders are not automatically prepared on upgrade.

Each explicit service invocation claims one unit of work. The subscription lane
is independent of the 120-second process lease. Another paid order cannot take
that lane merely because a process stopped. Other subscriptions have independent
lanes, including subscriptions owned by the same customer.

Before HTTP, the claim and exact attempt are committed and work changes from
`send` to `lookup`. A fresh source, claim, deadline and financial check precede a
send. No SQLite writer remains open across panel I/O. The adapter sends once.
Cancellation or an uncertain reply leaves durable lookup work; recovery uses the
same operation and attempt through the shared authenticated panel adapter.

Transient failures use bounded backoff from five to 300 seconds. A trusted
contract error requires review. A scoped `resource_unavailable` response also
requires review: the current lookup is integration-scoped and capabilities do
not pin a stable command namespace. That response is not treated as global
proof of absence. There is no automatic repost or replacement identity. The
contract needs qualified identity/absence evidence before a safe resend path
can be enabled.

A late valid reply still saves its immutable proof. It cannot clear a newer
claim. A newer lookup error cannot undo a commitment already recorded by the old
sender. A native rejection releases its serialization lane while retaining the
paid obligation for review. A response selecting an old rejected attempt is not
substituted for the successful attempt, even if its aggregate reports committed.

## Financial completion

A checked commitment, settlement and removal of only that order's hold commit
in one local writer when money remains eligible. Failure to release the hold
rolls back the local result; the next transport action remains lookup. Receipts,
obligations, purchased terms and historical closures are never deleted. A late
payment on a closed invoice cannot remove the hold of its replacement order.

Checked provider observations at or after the positive receipt that contradict
`CONFIRMED` require financial review. Raw callbacks and failed transport reads
do not establish that contradiction. The original receipt remains intact. A
technical commitment can still be recovered and retained, but it does not
silently settle financially disputed work. This conservative review barrier is
sticky until a dedicated financial-review workflow exists; a later positive
observation alone is not an implicit administrative resolution.

Both application admission and native reservation/invoice-claim guards require
unresolved paid rights to finish before further billing. Valid settlement
resolves that barrier. A subsequent checked financial conflict blocks billing
again without rewriting the earlier settlement or receipt.

Native desired-state commitment, current local/remote propagation, notification
and referral effects remain separate. Pending physical delivery does not undo a
paid period. Notification and referral orchestration are not implemented here.

## Verification and remaining acceptance

The composed local regression passed 168 cases at 93.24% statement/branch
coverage of this component and changed admission modules. It covers real SQLite
transactions, direct upgrade and rollback, native SQL bypasses, concurrent
claims, cancellation, lost replies, late completions, restoration omissions,
financial contradictions and subscription serialization. These tests use
invented provider/panel results; they do not prove installed API or commercial
acceptance. The original 34 migration checksums were independently compared
against the accepted adapter revision and were unchanged.

Remaining work includes durable preflight review, reviewed attempts and a
continuous checked effect chain for safe concurrent-renewal rebasing. A changed
revision currently requires review rather than silently changing the paid
execution basis. Namespace-qualified recovery, new subscription provisioning,
trial conversion, plan change, reversal, notification/referral orchestration,
customer/admin interfaces and live acceptance also remain pending.

Before enabling paid flows, verify product quota scope against native
enforcement, including the distinction between Double VPN traffic and ordinary
remote access. Matching numeric wire values does not establish equivalent
product rights.
