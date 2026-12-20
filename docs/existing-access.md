# Existing paid access

[English](existing-access.md) | [Русский](existing-access.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Native boundary](#topic-1)
1. [Command outcomes and verified refunds](#topic-2)
1. [Evidence](#topic-3)
<!-- /contents -->

**Resolving a paid order on a disabled subscription**

Upgrade the panel first and enable `conditional_client_writes=true`. A paid activation on a disabled card requires a pause version and a guarded write. Legacy reads cannot distinguish a repeated disable. Checkout stops before billing that card. Capability loss after payment leaves the obligation open.

1. In `/admin` open Payments → Needs review → order. Use Details and Event history to verify payment, owner, client ID, terms and operator intent. Neither webhook arrival nor provider verification proves when payment occurred.
2. Choose Retry fulfillment. If only a manual pause changed before the first claim, a warning appears. Back keeps the suspension and obligation. For an agreed full refund, choose Check payment and refresh after provider reconciliation. This button only requests a check.
3. Choose Enable and fulfill order only as a **new** decision to grant access. It covers this order and revision once. Review any intervening edit again. Verify fulfillment, access and availability of the next order.

No override is available for changed ownership or terms, missing evidence, an existing command claim or insufficient target capacity. Retain the history and follow the command outcome rules below for rejected or unknown writes. A retry never sends a second command. A quota suspension can be lifted with sufficient new capacity or an eligible reset. Another manual disable cancels that permission.

**Corrected order handling.** A verified paid renewal or paid change activates its reviewed target on successful application. Preserve a manual suspension on free changes and technical edits. A separate purchase creates its own client. A bot restriction has its own lifecycle. A finite paid target retaining usage must have remaining capacity at preview, reservation and execution. If conditions change, retain the obligation for reconciliation. Never infer permission to undo a later suspension from an old receipt or a duplicate event.

Sales exposes the early renewal window with a current value, proposal,
revision-checked save and cancel. Zero means expiry at or before now.
Any recognized owned card can be reviewed. No prior bot purchase is
required. Delay-start and unresolved technical facts stop checkout.
Renewal requires a finite expiry in the window. Hidden source terms
remain eligible. Changes require a different published target.

At confirmation, repeat the native reads and compare the selected client,
owner, stable fields, selected price, target group, policy and current
local revisions. The saved source and target accompany an immutable order.
The active change calculation selects closest enabled periods and preserves
the existing expiry. A positive charge uses ordinary checkout. Exact equal
rates use a zero-price reviewed service decision. No provider transaction or
referral contribution is created for that decision. The authorization view
unifies application scheduling without reclassifying free or manual service
as real money. Migration 54 introduces only bot-local records.

See [settlement checks and interrupted renewals](settlement-and-renewal.md)
for conflicting totals, dispute holds, late payments and cycle recovery.

<a id="topic-1"></a>

## Native boundary

The normal editbulk action in service/client.go fills existing configuration
and links, while preserveServerOwnedFields interprets a zero up/down pair as
an explicit reset. The adapter rereads the editable card, supplies its actual
inbounds and remark and omits assignment and IP overrides. A preservation
request requires a real nonzero observation. If both counters are zero the
ordinary API cannot promise preservation in the presence of fresh traffic.
Do not invent a counter or bill that case. Mode transitions on renewal,
overdue renewal cycles and full acquisitions explicitly select native reset.
The default adapter uses the existing endpoints.

A worker stores an absolute target before one edit. It rereads identity,
technical terms and counter bounds after timeout or restart. Already applied
evidence is final. A missing or ambiguous read cannot authorize a second
increment. Review mismatches separately. A concurrent administrator can
still edit between the last read and native Save. There is no compare-and-set
contract on those endpoints. The optional conditional native API wraps the
same save with a revision comparison inside its transaction. A checked zero
pair can then be preserved through the standard counter logic. Enable this
only after the separate panel API change is available.

A remaining-time change whose original expiry passes before a send claim
receives a durable outcome in migration 62. Paid changes retain the financial
fence for a verified refund. A free change releases its hold without editing
the native client. The staff history lists an expired free change under Closed
even though the original authorization remains in the audit trail. A funded
change awaiting its refund stays under Problems. Both keep the original bill
and expiry.
An observed regular reset-cycle advance can update the renewal precondition
when all other reviewed technical fields still match.

<a id="topic-2"></a>

## Command outcomes and verified refunds

The bot records a claim before each edit, then an immutable transport outcome
in migration 63. An explicit rejection, failed preflight or failed connection
cannot claim a matching manual change. Both arrival orders of a verified full
refund and rejection close just that obligation. Partial payments, disputed
amounts and missing command results do not authorize a release.

On the ordinary save route, a failure envelope can describe a failed
post-commit refresh. Its receipt remains unknown even when a fresh check
confirms the target state. A refresh-required success also needs readback.
See the [write contract](panel-contract.md#writes-and-recovery).

A lost response still permits exact readback for service recovery. Automatic
reversal additionally requires an affirmative response to the original
command, a matching observed result and all existing last-contribution checks.
An interrupted correction can finish through readback only after its own
acknowledgment. Missing or uncertain proof leaves the compensation under
review. Staff can inspect the response and observation as separate events.
There is no automatic replay of a claimed native mutation.

<a id="topic-3"></a>

## Evidence

Run the access lifecycle cases and the opt-in stand described in
cloud-acceptance.md. The stand renewed a manually seeded paid subscription
twice through the worker loop with one 30-day extension, preserving Name,
HAPP content, both current counters and both lifetime counters. Local tests
also exercise paid, equal-price and full acquisition changes, current role,
expiry boundaries, approval replay and a lost edit response.
