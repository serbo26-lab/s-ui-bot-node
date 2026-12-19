# Administrative FAQ management

[English](faq-management.md) | [Русский](faq-management.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Visibility and order](#topic-1)
1. [Delete and clear](#topic-2)
1. [Verification](#topic-3)
1. [Live rehearsal](#topic-4)
1. [Interface and texts](#topic-5)
<!-- /contents -->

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

<a id="topic-1"></a>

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

<a id="topic-2"></a>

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

<a id="topic-3"></a>

## Verification

The assembled aiogram application tests use shared local Telegram transport
and real SQLite. They cover visibility under hidden ancestors, native content
preservation, adjacent movement, duplicate clicks, confirmation cancellation,
restart, exact parent-page return, final-page clamping, branch route cleanup,
root clearing, role revocation and concurrent/stale mutations. Domain tests
also verify imported order ties, boundaries, explicit booleans and one winning
revision when two metadata operations compete.

<a id="topic-4"></a>

## Live rehearsal

Runtime head `7d0dcb1` passed Linux CI and Sonar with zero unresolved issues.
The dedicated test host ran that revision with the test panel process and
binary unchanged. Telegram Desktop 7.5.2, light mode at 1088 x 856, verified
hidden-child marking, section settings, hide/show, adjacent moves in both
directions, a named branch-delete preview, cancellation and the distinct
root-clear warning. All transitions retained message 413.

A guarded helper created only three synthetic entries: one root section with
a hidden child and a second root section. SQL inspection confirmed the child's
own visibility stayed false while the parent was hidden and re-enabled, and
confirmed the exact sibling order after each move. Opening and cancelling the
delete preview did not change revision 25.

After reopening the preview and an actual service restart, the helper resolved
its saved confirmation through the same navigation store and `TreeActions`
application handler. Branch deletion committed revision 26 and restored the
root list with the other section intact. The separately displayed clear plan
committed revision 27 through the same guarded path. The helper verified the
exact synthetic IDs/content before each mutation and closed the rehearsal
card through the real Bot API. The FAQ is empty again.

The local helper is
the private operational launcher `verify_faq_management.py`. It checks the fixed test
host, bot ID and deployment revision and drops privileges before SQL/token
access. It does not send a forged Telegram callback to polling: Windows UI
exercised preview/cancel/navigation; the actual domain mutation and real API
return rendering were exercised directly through the shared application
handler. The assembled-router tests cover confirmed callback routing.

The rehearsal left final documentation CI/Sonar review, real route assignment screens, mobile and alternate-display acceptance as separate work. Production remains outside the test targets. The later route selection below uses explicit bindings.

<a id="topic-5"></a>

## Interface and texts

Open My subscriptions → FAQ buttons in the Interface section of Admin.
Select articles in the desired order. Deselect and select again to move an
article to the end. Clear resets the draft. Check the preview and explicitly
save, or cancel. Hidden branches retain their settings. Deleting a page
removes its shortcut. Confirmed empty sets stay empty. Links and the FAQ root
are excluded from subscription shortcuts. Public cards page through visible
shortcuts eight at a time and verify membership again on click. Returning
reads the original card again with its native owner, page and reveal state.

The routes screen also lists the approved stable route keys and imported
bindings. Select a route, pick one page or clear, preview and save. No route
is inferred by title. The FAQ revision protects both operations against
concurrent edits. Migration 59 adds only the ordered bot-side selection.
