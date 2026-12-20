# Historical panel command adapter

[English](panel-commands.md) | [Русский](panel-commands.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Immutable intention and execution fence](#topic-1)
1. [Transport and recovery](#topic-2)
1. [Remaining application work](#topic-3)
<!-- /contents -->

The closed proposal survives only in tests/support/rejected_panel to run its
contract vectors. The service wheel has no such endpoints or settings.

Status: stopped proposal, 2026-12-15. This document records the adapter built for
the rejected storage-backed panel command stack. It is not an accepted native
API contract. Panel PRs #41–#45 and dependent bot PR #76 must not proceed under
these assumptions. See [the reassessment](panel-api-reassessment.md) and
[current boundary](panel-contract.md). No runtime or production command is enabled.

The bot adapter implements the proposed native `renew` and `access_control`
boundary. It does not expose a customer handler, start a worker, apply an order,
collect money or change runtime configuration. Panel PR #45 reached review at `2f3ec3c` and closed without merge or deployment. The proposal still required installed API conformance and a durable bot application coordinator.

<a id="topic-1"></a>

## Immutable intention and execution fence

`Command` stores the business identity and typed terms. `ExecutionAttempt` stores
the current execution revision and a separate attempt identity. Retrying after a
reviewed rejection changes the execution hash and preserves the business hash.
The request codec retains null quota/reset fields and omits only the fields
explicitly optional in the native wire contract. Integer values are exact signed
64-bit values. Frozen nested objects are revalidated before serialization and
transport, including objects supplied through unvalidated model-copy operations.

Eight invented vectors were compared with the actual native Go coordinator's
decoder and canonical encoder. They cover unlimited and finite quota, an integer
above the JSON floating-point precision boundary, cycle restart, reviewed retry,
and restriction/clear variants. Their bytes and hashes are pinned in
`tests/fixtures/panel/commands-v1.json`, with the native source revision. The
privacy check permits only the fixed mathematical precision value in addition
to its existing invented identifiers; neighboring values remain rejected.

The existing immutable paid-snapshot codec and migration definitions are
unchanged. A future application coordinator must persist its verified snapshot,
the exact command and attempt before any command request. It must not rebuild
paid terms from a mutable catalog during recovery.

<a id="topic-2"></a>

## Transport and recovery

All panel requests share the existing bounded HTTPS client, configured identity,
file-backed credential, response limit, timeout, redirect and environment policy.
Every command/lookup checks fresh capabilities. A command absent from the
credential's explicit capabilities cannot cause a write.

`execute_command` sends one request and never retries it. A trusted contractual
rejection remains a rejection. A lost, oversized, malformed or mismatched reply,
or an unrecognized status response, becomes `PanelCommandOutcomeUnknown` without
retaining payloads or credentials. That error is not permission to create another
order or operation. `command_status` retrieves the saved operation and exact
attempt; GET retries and further application decisions belong to its caller.

Receipts must match installation, owner, subscription, operation, order, kind,
business hash, attempt identity and request hash. A selected committed attempt
must match the original execution revision and immutable effect. Current history
cannot precede that effect. An older rejection is retained even if the operation
later commits through a reviewed attempt.

The adapter does not duplicate native quota, reset or access calculations. The
panel owns those calculations and physical reconciliation. Committed desired
access and current local/remote delivery are distinct facts; pending delivery
does not convert the paid grant into failure or authorize another period.

The execution-context read verifies both customer and subscription identity.
Unknown access review stays explicitly unknown; it is not interpreted as proof
that disabled access is unrestricted.

<a id="topic-3"></a>

## Remaining application work

The next boundary must persist attempts, claims, unknown outcomes and immutable
receipts; enforce customer/subscription serialization; map verified money and
frozen terms to one business operation; recover through the panel lookup; and
separate access delivery from user notification. Full purchase, renewal, plan
change, trial, reversal and referral acceptance remains pending. Protocol tests
do not establish those scenarios or authorize production use.
