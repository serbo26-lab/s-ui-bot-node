# Confirmed catalog visibility

This boundary changes commercial sale visibility only. Publishing or hiding an
offer does not provision access, edit panel clients, move groups, change period
terms, cancel invoices or remove existing rights. Hidden offers remain stored
with their stable keys, mapping and complete renewable period values.

## Shared reads and states

`CatalogEntries` reads draft, hidden and published offers from a single SQLite
snapshot through the same metadata/period decoder. `CatalogDrafts.get()` uses
that decoder while retaining its draft-only guard. There is one `Offer` value
type with explicit `SaleState`; there is no duplicate live-offer metadata model.
Existing draft mutation methods continue to reject live offers.

Selected-group validation is shared with confirmed native group selection. It
requires the selected local panel configuration key, exact native name and
current configured-node/IP facts. Native group names have no opaque profile ID,
enabled flag or monotonic revision. Known zero locations and explicit unlimited
IP access remain valid; missing facts do not become zero or unlimited. The bot
selects an existing panel group and never creates one.

## Preview and confirmation

A proposal retains the stable offer key, expected offer revision, current state,
explicit hidden/published target, exact local mapping and reviewed group facts.
Its source must be a current bound administrative view. There is no operation
that returns a published/hidden offer to draft.

Publishing requires a mapping and at least one enabled valid period. Before and
after the panel read, local source/revision/mapping checks run again. Hiding does
not require panel availability; a panel outage must not prevent withdrawing an
offer from new sale. A no-op target does not advance the revision.

Confirmation reads current selected-group facts again and compares the complete
projection with the proposal. A change requires another review. The SQL write
then rechecks source, expected revision, previous state and unchanged mapping
inside `BEGIN IMMEDIATE`. Only sale state, parent revision and update time change.
Concurrent confirmations produce one change; an obsolete callback cannot undo a
later visibility choice. SQL failure rolls the entire local change back.

Visibility is ordinary administrative configuration, not a financial entitlement
command. A duplicate stale confirmation reports a revision conflict instead of
pretending to be a saved financial receipt. The existing navigation/publisher
adapter must still enforce the administrator's current role on every action and
restore the real source after confirmation.

No local write transaction spans network I/O. Source expiry is checked using a
fresh clock after the read. Cancellation propagates and provider read errors do
not authorize a write. There is no cross-system atomicity claim: checkout and
the future entitlement operation must revalidate current panel facts separately.

## Delivery state

This is the local publication boundary. It is not connected to the administrative
catalog screens or a live scoped panel installation yet. Existing test-bot sales
cards remain synthetic. Published-offer metadata/period editing, used-entry
removal guards, immutable orders and public checkout remain separate work.

The publication boundary itself adds no schema. Native selection storage now
uses additive bot migration 35; no panel migration or deployment is involved.
Earlier implementation evidence follows. The initial focused set passed 99 cases and
the full catalog regression set passed all 218 cases. Ruff and strict mypy pass
across 302 source files. PR #56 final head `c92fd7a` passed all 1,446 Linux CI
cases at 94% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `0d58d5d`. This boundary alone adds no
completed-scenario percentage point.
