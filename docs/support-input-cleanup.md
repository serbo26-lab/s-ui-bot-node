# Original support input cleanup

[English](support-input-cleanup.md) | [Русский](support-input-cleanup.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Accepted source ownership](#topic-1)
1. [Presentation proof](#topic-2)
1. [Delivery and limits](#topic-3)
1. [Verification](#topic-4)
<!-- /contents -->

Code revision `5362ce6` passed required CI/Sonar and dedicated text-source
acceptance. Migration 15 is deployed on the test runtime and is immutable,
along with migrations 1–14. Final documentation checks and PR merge remain
required. Production is unchanged.

<a id="topic-1"></a>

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

<a id="topic-2"></a>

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

<a id="topic-3"></a>

## Delivery and limits

The worker uses shared actor locks, ordered delivery steps, leases, bounded
batches and finite retries. It rechecks current access and administrator rights
before every attempt and reconciles interrupted work before denying new work.
Only the recorded private source message is targeted. An unknown delete retries
that fixed target; it never creates another history send or guesses message IDs.
Telegram deletion rejection is retained as a terminal outcome. Invalid input and
sources predating enrollment are preserved.

<a id="topic-4"></a>

## Verification

All 848 CI tests pass at 95% coverage. SonarCloud reports an OK quality gate and
zero unresolved findings. The local compatibility set passes 95 cases. Focused
cases cover source-registration rollback, schema-14 no-backfill upgrade,
partial/unknown presentation, ordinary footer proof, exact late-album revisions,
private notes, changed topics, access revocation, restart and uncertain fixed
deletes. Historical-schema fixtures explicitly seed old columns rather than
running modern intake against an unmigrated database.

Dedicated API/Desktop acceptance enrolled one new synthetic text reply, confirmed
its accessible history presentation and completed its fixed deletion job. The
original disappeared from the client while its one stored history record
remained visible. After a real service restart, a Telegram forward probe returned
the specific missing-message result for that original. Prior message rows and
FAQ were unchanged, old sources were not backfilled, and the synthetic ticket
was closed afterward. Deployment and controlled restart had zero automatic
restarts; the test panel was unchanged.

Operational identities and receipts remain outside Git. Live album/topic cleanup
and mobile/independent-account rendering were not exercised in this rehearsal;
their local protocol tests do not establish client compatibility.
