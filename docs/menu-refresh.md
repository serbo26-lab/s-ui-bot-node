# Reply-keyboard delivery

Telegram does not provide an operation to replace another user's reply keyboard
silently. A new keyboard must accompany a message. The application therefore
compares rendered keyboards and sends a short SQL prompt only when a refresh is
needed. `/start` and `/menu` remain explicit commands with their own content rules.
No immediate refresh is promised for an offline client.

## Stored intent and delivery result

Migration 25 adds one latest keyboard intent per existing customer. It references
the shared `telegram_delivery_jobs` table and never creates another user registry,
transport worker or delivery-step state machine. Preparing the frozen text plan
and replacing the current intent commit in the same SQLite transaction.
Transport runs after commit through `DeliveryRunner`.

The fingerprint covers the rendered reply keyboard, including labels, order and
keyboard options. Unrelated setting revisions, feedback changes or prompt edits
do not resend an identical keyboard. Removal is an explicit distinct keyboard
state. Returning to a previously used keyboard after another one creates a new
intent; an old successful receipt cannot incorrectly suppress the restoration.

Each explicit command has a stable source-update identity. Replaying a current
command returns its original immutable plan; a changed payload conflicts.
Superseded commands cannot replace a newer intent. The stored source-update
boundary also advances for interactions that need no new send, so replaying a
no-op event cannot later become a fresh notification. Periodic scans have no
source-update identity and use the current intent's state for deduplication.

## Concurrency and uncertainty

Parallel scans prepare one plan. A live inflight plan is retained until its
result or lease expiry is reconciled; another explicit command reports temporary
unavailability instead of replacing that live attempt. Unsent obsolete plans
must fail the current-intent/rendered-keyboard eligibility check before transport.
The runtime adapter must serialize each actor's refresh with normal intake and
recheck its allowed-role predicate and current rendered keyboard.

Successful sends are retained across restart. A rate-limit rejection uses the
shared delayed retry. An interrupted or uncertain send becomes `ambiguous`, and
periodic scans keep that terminal result rather than blindly creating another
request. A later real interaction may request a fresh delivery. The earlier
uncertain send remains recorded and is never labelled successful. Telegram
exactly-once delivery is not claimed.

Blocked/rejected recipients retain their terminal outcome without a repeated
scan notification. Permission must still be checked before every API attempt;
the customer directory grants no permission by itself. Scans use bounded keyset
pages from that same directory.

Text plans accept only private `SendMessage` chunks, with native entities
preserved and the requested keyboard on the final chunk only. Payloads, recipient
identities and source references remain in protected runtime SQL and are excluded
from representations, logs, documentation and repository fixtures.

## Delivery state

Receipt PR #54 final head `8b4a4a8` passed 1,402 Linux CI cases at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `05ece3e`. Migration 25 is undeployed; applied migrations 1–24 remain
immutable.

## Runtime adapter

Explicit `/start`, `/menu`, administrative keyboard preview and withdrawn-root
notices use the same delivery service and actual source-update identity. Welcome
rendering retains SQL text, native entities and verified bot-name substitution.
The generic native text planner is shared by immediate and durable text delivery;
the refresh service does not maintain its own splitting/formatting implementation.

After a completed private interaction, the middleware compares an existing
keyboard intent. It does not append another prompt when an explicit response has
already handled that update. Automatic prompts disable notification sounds.
It defers automatic refresh while an input form or
its confirmation is active. Input cancellation and existing feature navigation
keep their own state and ownership checks. A busy explicit request receives an
SQL retry explanation without replacing the live inflight plan or its keyboard.

The lifecycle-owned worker scans at most 16 existing customers per cycle, using
a five-second pause and a keyset position. A separate bounded retry selection
joins only current keyboard intents and applies the shared first-incomplete-step
and due-time predicates before its limit. Obsolete jobs, future rate limits and
live leases cannot starve current runnable recipients. Terminal failed or
ambiguous sends do not enter that retry selection.

Each actor shares the same locks with normal Telegram intake. Current allowed
role, current rendered keyboard and intent identity are rechecked before network
I/O. Merely being present in the customer catalog does not grant prototype
access. Construction starts no task; dispatcher startup/shutdown owns the single
worker. Failed automatic refresh does not turn a successfully completed business
action into a handler error. Diagnostic records include bounded operation labels
and exception classes, never payloads or recipient details.

The initial adapter set passed 88 local menu, administrator, prototype and native
content-delivery cases. After adding the busy-request explanation, all 163
expanded receipt, welcome, information/link, FAQ-input and support-closure cases
passed. Final CI/Sonar and dedicated live acceptance are still required. No
additional goal point is assigned yet.
