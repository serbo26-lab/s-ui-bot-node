# SQL FAQ tree

[English](faq.md) | [Русский](faq.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Reads and visibility](#topic-1)
1. [Writes and conflict handling](#topic-2)
1. [Feature routes](#topic-3)
1. [Verification scope](#topic-4)
<!-- /contents -->

The FAQ uses the shared `content` table for titles and original body/entity
pairs. Tree metadata is separate: stable numeric ID, parent, optional external
URL, visibility, ordering and timestamps. Root ID 0 represents the main FAQ
text. A new database has an empty root and no articles or route bindings.
No historical instructions are embedded in Python or restored during startup.

Migration 4 adds this structure without changing earlier migration checksums.
The `faq_meta` row records initialization and a monotonically increasing tree
revision. It is not a signal to infer bindings from article titles. The
production import must explicitly preserve existing IDs, parent relationships,
body entities, visibility, sort order, timestamps and route assignments. The
synthetic schema-3 upgrade test proves only local schema/data preservation;
production FAQ migration has not been performed.

<a id="topic-1"></a>

## Reads and visibility

`FaqRepository.page` reads the entry, child count, child page and revision in
one read transaction. Children sort by `(sort_order, id)` with ten per page by
default. A hidden ancestor hides its complete subtree, including direct reads
and feature-route targets. Re-enabling it preserves every child's individual
enabled flag. Administrative preview can explicitly request hidden entries;
the application must check the configured administrator role first.

An external URL button may contain retained descriptive content, but it is not
a parent or a route target. URLs are validated without contacting the external
host. HTTP, HTTPS and Telegram destinations are retained exactly; the bot does
not silently truncate a URL or rewrite HTTP to HTTPS. Button labels are
validated before persistence rather than silently shortened.

<a id="topic-2"></a>

## Writes and conflict handling

Every administrative mutation requires the revision from its displayed
preview. `BEGIN IMMEDIATE` verifies that revision before changing anything;
metadata, content updates and the new revision commit together. A concurrent
edit, reorder, new section or changed binding invalidates the older preview.
The editor must refresh and show the changed content instead of overwriting it.

Database foreign keys and triggers also prevent missing parents, cycles,
children under URL buttons, converting a bound/parent page to a URL and deletion
of the root. Repository errors are typed as unavailable, conflict or invalid
tree input. The Telegram boundary supplies user-facing SQL messages; it must
not send raw exception text or SQLite diagnostics.

Reordering requires every current child exactly once, including hidden entries.
Moving an entry retains its stable ID. There is no application depth limit.
Recursive queries use deduplication; branch deletion uses deferred parent
constraints rather than cascading through a fixed trigger-depth limit.

Deleting a branch is atomic and removes its route targets. Associated content
rows become tombstones, so a later resource seed cannot resurrect them. Clear
requires its own explicit UI confirmation and the displayed revision. It
removes all non-root entries, unbinds routes and empties the root content.
Registered route definitions remain; the next startup never reassigns them.
Deleted numeric IDs are never reused by ordinary insertion.

<a id="topic-3"></a>

## Feature routes

Features explicitly register only their agreed route keys. Registration adds
an unbound definition and never guesses a page from its title. Administrators
can assign an existing page or root, or remove a binding. Renaming and editing
a target retain its binding; hiding or deleting the target makes the public
route unavailable without falling back to old instructions. Unknown keys are
not created by a binding operation.

Route registration is code-level wiring, not an administrative arbitrary
callback editor. Feature-specific selections, such as subscription shortcut
buttons, must reference these persistent IDs/bindings and distinguish an
intentional empty selection from missing legacy settings.

<a id="topic-4"></a>

## Verification scope

Tests cover formatted content round trips, direct and route-based ancestor
visibility, hidden-child preservation, pagination/order, root edits, exact URLs,
stable routes after renaming, unbinding and restart, deletion/clear, stale
confirmations, concurrent saves and invalid tree mutations. A 1,100-level tree
can be read and removed. A database created with migrations 1..3 retains
formatted content and bound navigation through migration 4.

The user browser is now wired into the dedicated test runtime; its live
acceptance is recorded in [FAQ browser](faq-browser.md). Administrative edit
drafts and atomic publication are described in [FAQ editing](faq-editing.md).
[Administrator controls](faq-management.md) followed the original tree implementation. An actual production FAQ import is not established by these checks.
