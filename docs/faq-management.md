# Administrative FAQ management

Each section or URL button opens its own settings from the existing manager.
The settings screen shows effective public visibility and the number of nested
sections/buttons. It distinguishes a directly hidden entry from an enabled
entry beneath a hidden ancestor. Hidden children remain in administrative
lists with a SQL-defined marker.

All administrative FAQ workflows use `AdminFaqScreens` for publication,
private owner/role-bound origins, Back and Close. The text editor retains its
draft-specific cancellation before using that same return renderer. The
shared navigation dispatcher performs the current-role check and actor
serialization before entering either workflow.

## Visibility and order

Visibility actions store an explicit desired boolean and the displayed tree
revision. `set_enabled` changes only entry metadata; it never rewrites article
content or individual descendant visibility flags. Hiding an ancestor takes
its whole branch out of public browsing and feature routes. Re-enabling it
preserves each child's own enabled state.

The settings snapshot reads entry data, ancestor visibility, branch count,
adjacent-move availability and tree revision in one read transaction. Move
buttons are omitted at the relevant list boundary and never offered for root.
Moves include hidden entries and URL buttons in the same sibling order.

`shift` accepts only an adjacent direction, verifies the displayed tree
revision under `BEGIN IMMEDIATE`, swaps the two positions and normalizes the
sibling sort values through the same writer as explicit reordering. This
also handles equal sort values retained by an import. Failed boundary and
stale requests leave the tree revision unchanged. Duplicate old callbacks
cannot move an entry twice or reverse a later visibility decision.

## Delete and clear

Delete first displays a separate preview naming the section and its nested
entry count. No content changes while opening that preview, cancelling it or
closing its card. The confirmation stores target ID, operation, displayed
tree revision and actual return context. Clear is a distinct root-only
operation with an explicit warning about all entries, root text and bindings.

After confirmation, the existing transactional FAQ delete/clear operations
remove content and bindings together. Another administrator's mutation
invalidates the entire preview before deletion. A retry of an old confirmation
cannot select a new target or apply against a newer revision. Removed IDs are
never reassigned to another section.

Deleting a branch returns to its original parent and child-list page, clamped
only if that page no longer exists. Clearing returns to the root manager.
Back from a confirmation returns to current settings without mutating content.
Close removes only its display context and does not execute the preview.

## Verification

The assembled aiogram application tests use shared local Telegram transport
and real SQLite. They cover visibility under hidden ancestors, native content
preservation, adjacent movement, duplicate clicks, confirmation cancellation,
restart, exact parent-page return, final-page clamping, branch route cleanup,
root clearing, role revocation and concurrent/stale mutations. Domain tests
also verify imported order ties, boundaries, explicit booleans and one winning
revision when two metadata operations compete.

Live test-host acceptance and exact-head CI/Sonar remain required before this
feature merges. Production remains outside the test targets. Route-assignment
screens will be wired with the actual feature routes rather than inventing
bindings or selecting articles from their titles.
