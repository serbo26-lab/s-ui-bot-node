# Durable FAQ edits

Migration 5 adds owner-bound editing drafts. Drafts are separate from displayed
navigation: a navigation token identifies a screen, while a draft identifies
one edit, its target and the version of the published FAQ it was based on.
This layer has no Telegram dependency and grants no administrative access.
Handlers must verify the current configured administrator before every action
and before capturing a message.

## Lifecycle

Beginning an edit snapshots the target, parent, visibility, content and tree
revision under `BEGIN IMMEDIATE`. Creating an entry snapshots its parent and
keeps the new title/body/URL unpublished. Each actor has at most one active
draft; beginning another supersedes the old draft atomically. Another actor's
draft is independent.

Input and preview states expire one hour after creation. The input field is
explicit. A message must have a newer ID than the saved input watermark; its
capture changes the draft to preview and advances its revision. Duplicate,
older and unsolicited messages do not change the draft. Requesting another
field advances the revision and never moves that watermark backwards. Bodies
retain their original text and every native entity. Titles are plain button
labels, and URL fields retain validated destinations. An explicit empty-body
action preserves intentional empty content.

The Telegram application must serialize actor interactions through its shared
actor lock, cancel input when opening another menu or command, and retain the
actual origin view. These are application responsibilities, not implied by a
database session. The editor must show its draft as a preview before Save.

## Publication and recovery

Save checks ownership, the exact displayed draft revision and preview phase.
It then checks the original tree revision, publishes through the shared FAQ
write functions, increments the tree revision and marks the draft saved in
the **same SQLite transaction**. No network call belongs inside this unit.

A failure after the content write but before the receipt rolls back both.
A lost Telegram response after commit can be retried with the original draft
ID and confirmation revision: Save returns the recorded entry ID without
changing content or creating another entry. Saved receipts remain readable
after input expiry and after later edits or deletions; replay never recreates
a deleted entry. Cancelled and superseded drafts cannot be saved. Saved
receipts currently have no automatic purge; define a retention policy before
adding one, rather than weakening replay protection implicitly.

Another administrator's committed FAQ mutation invalidates the original tree
revision. A conflict leaves the draft intact, so the application can explain
the change and request a refreshed edit instead of silently overwriting it.
The editor cannot convert a page into a URL button as a side effect of URL
input. The existing FAQ tree constraints still apply to every write.

## Verification

Real SQLite tests cover restart, formatting, owner isolation, input watermarks,
superseded/cancelled sessions, expiry, explicit empty content, update target
preservation, stale tree versions and five concurrent confirmations creating
one URL entry. A failing SQLite trigger on the saved-receipt write demonstrates
rollback of the earlier content insert and tree revision, followed by a clean
retry. A schema-4 database retains its existing FAQ through migration 5.

## Administrative interface

The test application now exposes `/admin` and the SQL-defined administrator
menu. Its FAQ manager shows the current child page, including hidden entries,
and opens the same stable IDs. URL entries can be inspected administratively
without allowing the public browser to treat them as article parents.

The first editor supports root body editing, section creation, nested sections,
URL-button creation, renaming, body/URL edits and explicit empty bodies. Input
prompts and unpublished previews use the shared publisher and existing message.
Long previews paginate without truncating the saved value. Creating an entry
opens its management card after publication; Back restores its actual parent
and list page. Updating an entry restores its existing management origin.

All entry, callback and message paths check the configured administrator.
Shared navigation resolves callbacks and applies the current role under one
actor lock. A route also declares its required role, so a missing stored flag
does not grant access. Historical origin reads restore context but cannot
reactivate superseded callbacks. Commands, main-menu selections and navigation
outside the draft end input. Closing an unrelated card does not cancel a newer
draft; closing an expired draft still removes its own card.

Starting another draft carries forward the highest previously captured message
ID for that actor, preventing a repeated old message from entering a new edit.
Target-specific cancellation checks both draft identity and revision. SQL
validation failures and conflicts produce resource messages, never raw errors.

Visibility controls, reordering, branch deletion/clear confirmation and route
assignment are follow-up UI work; their existing domain operations remain
available for tests and future wiring. They are not represented by inactive
buttons. The first editor's live acceptance is pending and production FAQ has
not been imported or changed.
