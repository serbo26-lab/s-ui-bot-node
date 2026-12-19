# Durable FAQ edits

[English](faq-editing.md) | [Русский](faq-editing.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Lifecycle](#topic-1)
1. [Publication and recovery](#topic-2)
1. [Verification](#topic-3)
1. [Administrative interface](#topic-4)
1. [Live rehearsal](#topic-5)
<!-- /contents -->

Migration 5 adds owner-bound editing drafts. Drafts are separate from displayed
navigation: a navigation token identifies a screen, while a draft identifies
one edit, its target and the version of the published FAQ it was based on.
This layer has no Telegram dependency and grants no administrative access.
Handlers must verify the current configured administrator before every action
and before capturing a message.

<a id="topic-1"></a>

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

<a id="topic-2"></a>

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

<a id="topic-3"></a>

## Verification

Real SQLite tests cover restart, formatting, owner isolation, input watermarks,
superseded/cancelled sessions, expiry, explicit empty content, update target
preservation, stale tree versions and five concurrent confirmations creating
one URL entry. A failing SQLite trigger on the saved-receipt write demonstrates
rollback of the earlier content insert and tree revision, followed by a clean
retry. A schema-4 database retains its existing FAQ through migration 5.

<a id="topic-4"></a>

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

Visibility, reordering and branch deletion/clear confirmation are now available
through the manager's section settings; see [FAQ management](faq-management.md).
Route-assignment screens followed later. The recorded test did not import or change production FAQ.

<a id="topic-5"></a>

## Live rehearsal

Head `d9aa922` passed Linux CI and Sonar with zero unresolved issues and ran on
the designated test bot and host. Telegram Desktop 7.5.2, light mode at 1088 x
856, exercised the administrator menu, creation of a section, native bold
input, preview, publication and the resulting user FAQ. Before Save, SQL still
contained only the empty root. The unpublished draft retained its body and
bold entity across an actual systemd service restart. Save then created one
entry and returned to its management card in message 407. User browsing opened
the published entry and returned to the root in message 411.

The rehearsal ended by verifying the fixture's IDs, content and revision,
closing its two cards through the real Bot API and clearing only that synthetic
FAQ. The FAQ is empty again. The test service remained active with zero
automatic restarts and no error markers in a bounded 15-minute journal sample.
The deployment verified the test panel process and binary were unchanged.

The local operational helper is
the private operational launcher `verify_faq_editor.py`; it rejects any other test
deployment identity or revision and drops privileges before accessing SQL or
the test token. This evidence does not claim mobile acceptance, production
migration or live acceptance of the pending management actions.
