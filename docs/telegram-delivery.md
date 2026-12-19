# Durable Telegram delivery

[English](telegram-delivery.md) | [Русский](telegram-delivery.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Migration 11 stores ordered private-chat delivery plans and per-method known
results. A plan has a feature scope and stable source reference. Identical
enqueue returns the original job, while a changed recipient or request conflicts.
Request bodies, media references and recipients stay in the protected runtime
database and are excluded from object representations. They must not be logged.

The allowlist covers text/rich/media sends, edits of a known private-chat
message, markup edits and deletion of a known message. Existing Telegram file
references are accepted; URL fetching and direct uploads are rejected. Product
features still construct their own content and authorize their own recipients.
The runner rechecks current feature eligibility before claiming work and again
before network I/O. It grants no administrator role and performs no panel work.

SDK request defaults are resolved to explicit values when queued. Rich-block
discriminators, native entities, explicit empty values and media metadata survive
serialization and restart. A later SDK or bot default cannot silently change
the queued parse mode. Unsupported fields/methods, paid broadcast and unrelated
business/topic/ephemeral targets are rejected without echoing their payload.

Only the first incomplete method can be claimed, under a short SQLite write
transaction. The claim has a unique lease and finite lifetime. Telegram I/O
runs outside that transaction. A successful response saves its actual result
message ID using the exact lease; another worker cannot complete an obsolete
attempt. A complete prefix remains available after restart and is never resent.

## Unknown outcomes

A network, timeout, server or response-decoding failure after entering a new
send does not prove that Telegram rejected it. The step becomes `ambiguous`,
and the rest of the plan stops. An interrupted inflight send follows the same
rule after its lease expires. A crash between a successful API response and its
SQLite receipt is also ambiguous. Automatic recovery never resends it blindly
or fabricates a successful display receipt. The feature must expose this state
and retain original input until it can reconcile presentation.

Edits/deletes target a known message and request a fixed final state. Their
unknown outcomes can be retried after backoff, with at most three API attempts.
Telegram's already-unchanged/already-absent responses confirm that fixed state.
The returned message/chat must match the request. Exhaustion stops work and
does not authorize deleting customer input or marking history displayed.

A rate-limit response is an explicit rejection and delays retry until Telegram's
specified time. Other explicit API rejections fail the step. Stored outcome codes
are bounded constants; provider error strings are not copied into the database.
Cancellation during a new send retains ambiguity. Errors before API entry can
release the unsent claim for retry without inventing an unknown send.

Expired inflight work is reconciled before checking permission for another API
attempt. Losing access cannot leave an interrupted send falsely labelled active;
it becomes ambiguous without making a network call. A fixed-target retry still
requires current eligibility. Unselected ready requests can be discarded without
changing an inflight request's unknown outcome.

## Application responsibilities

`due(scope)` returns a bounded batch of due first-incomplete steps, including
expired leases for reconciliation. It never schedules a suffix behind failed or
ambiguous work. The runner executes one step per call; feature workers own wakeup,
authorization, page binding, notification replacement and semantic receipts.

Feature recovery applies the same first-incomplete-step predicate before its
batch limit. A future retry or live lease must not consume a batch slot while
another recipient has runnable work. Already-finished delivery jobs remain
eligible until the feature commits its completion receipt. Failed or ambiguous
publication jobs remain eligible for terminal handling, not another send.
Only fixed SQL fragments are shared; timestamps, recipients and limits remain
bound parameters. Tests exercise more than one batch of deferred history,
sender-presentation and UI-cleanup jobs, ordered suffixes and expired leases.

For support, a presentation result must precede exact displayed-revision
receipts and source-message deletion. A new counterpart notice must have a known
result before the old notice is deleted. This delivery component does not mark
support history shown, delete original input, resolve unknown sends or provide
exactly-once Telegram delivery by itself.

Tests use a local transport and real SQLite. They cover concurrent claims,
restart, interrupted sends/edits, changed-plan conflicts, immutable native payloads,
rate limits, access revocation, cancellation, stale leases, result-persistence
failure, malformed responses, bounded due work and schema-10 upgrade. No live
recipient or deployment detail is included in repository fixtures.
