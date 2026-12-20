# Confirmed catalog visibility

[English](catalog-publication.md) | [Русский](catalog-publication.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Shared reads and states](#topic-1)
1. [Preview and confirmation](#topic-2)
1. [Delivery state](#topic-3)
<!-- /contents -->

**Corrected publication check.** At least one period must be enabled and every enabled period must cost at least one ruble before discounts. Review legacy prices explicitly in [the catalogue](offers.md) before publishing.

This boundary changes commercial sale visibility only. Publishing or hiding an
offer does not provision access, edit panel clients, move groups, change period
terms, cancel invoices or remove existing rights. Hidden offers remain stored
with their stable keys, mapping and complete renewable period values.

<a id="topic-1"></a>

## Shared reads and states

`CatalogEntries` reads draft, hidden and published offers from a single SQLite
snapshot through the same metadata/period decoder. `CatalogDrafts.get()` uses
that decoder while retaining its draft-only guard. There is one `Offer` value
type with explicit `SaleState`; there is no duplicate live-offer metadata model.
Existing draft mutation methods continue to reject live offers.

Selected-group validation is shared with confirmed native group selection. It
requires the selected local panel configuration key, exact native name and
current configured-node/IP facts. Native group names have no opaque profile ID,
enabled flag or monotonic revision. An administrator can bind an empty group
and see its actual zero locations. Publication needs at least one enabled
member and all members must support assignment, including disabled ones.
Explicit unlimited IP access remains valid. Missing facts stay unknown.

<a id="topic-2"></a>

## Preview and confirmation

A proposal retains the stable offer key, expected offer revision, current state,
explicit hidden/published target, exact local mapping and reviewed group facts.
Its source must be a current bound administrative view. There is no operation
that returns a published/hidden offer to draft.

Publishing requires a mapping, a ready group and at least one enabled valid
period. Local source, revision and mapping checks surround the panel read.
Hiding an offer remains available during a panel outage. A no-op target keeps
the revision unchanged.

Confirmation reads current selected-group facts again and compares the complete
projection with the proposal, including exact node IDs. Readiness is checked
again for proposals saved by older versions. A change requires another review.
The SQL write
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
fresh clock after the read. Cancellation propagates and a failed read blocks publication. Customer cards
hide purchase actions until the group is ready. Both checkout and application
independently revalidate native facts. Existing subscribers can renew hidden
offers within the configured renewal window.

<a id="topic-3"></a>

## Delivery state

The runtime exposes publication through Sales with current group checks,
metadata and period editing, usage guards and independent checkout review.
See [catalog](catalog.md) and [existing access](existing-access.md).

The publication boundary itself adds no schema. Native selection storage now
uses additive bot migration 35; no panel migration or deployment is involved.
Earlier implementation evidence follows. The initial focused set passed 99 cases and
the full catalog regression set passed all 218 cases. Ruff and strict mypy pass
across 302 source files. PR #56 final head `c92fd7a` passed all 1,446 Linux CI
cases at 94% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `0d58d5d`. This boundary alone adds no
completed-scenario percentage point.
