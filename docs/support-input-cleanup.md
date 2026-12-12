# Original support input cleanup

Status: candidate implementation on `feat/support-input-cleanup`. Migration 15
has not been deployed. Deployed migrations 1–14 stay immutable. No original
input has been removed from the dedicated runtime by this implementation yet.

## Accepted source ownership

Topic and body acceptance record the exact original private-chat message ID in
the same transaction as the input transition. A source belongs to one form and
actor. A failed registration rolls back posting rather than leaving an accepted
message without its ownership record. Invalid input is not enrolled. Cancelled
or unfinished forms cannot authorize cleanup.

The first accepted album file is enrolled with the saved form. Later bound
parts retain the revision that first contains each file. Duplicate album
updates do not enroll another source. Only already enrolled forms acquire late
sources; upgrade does not infer historical ownership from old message IDs.

## Presentation proof

A frozen history plan retains exact accessible `(message_id, revision)`
references, including private notes only in an authorized administrative view.
These are separate from public unseen-message receipts. It also retains the
displayed subject hash without copying another subject body into the ledger.

Only complete confirmed primary presentation or complete ordinary footer
controls can queue original deletion. The actor, ticket and entry role must
match the accepted form; its saved result and exact revision must be accessible
in that page. A topic additionally requires its displayed subject hash. A later
album part cannot be removed using an earlier rendered revision. Unknown sends,
partial plans and unavailable media provide no cleanup proof.

The completion transaction selects one fixed-target deletion job for each proven
source. Original messages never become disposable UI artifacts. Durable proof
outlives temporary navigation contexts, and deleting the Telegram original does
not remove stored ticket history or its retained file references.

## Delivery and limits

The worker uses shared actor locks, ordered delivery steps, leases, bounded
batches and finite retries. It rechecks current access and administrator rights
before every attempt and reconciles interrupted work before denying new work.
Only the recorded private source message is targeted. An unknown delete retries
that fixed target; it never creates another history send or guesses message IDs.
Telegram deletion rejection is retained as a terminal outcome. Invalid input and
sources predating enrollment are preserved.

Focused SQLite/transport tests are in progress. Broader compatibility, required
CI/Sonar and dedicated live acceptance remain necessary before release. This
candidate does not change the panel or production runtime.
