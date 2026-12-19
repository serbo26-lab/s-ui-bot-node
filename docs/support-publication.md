# Support presentation receipts

[English](support-publication.md) | [Русский](support-publication.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Explicit display choice](#topic-1)
1. [Runtime and navigation](#topic-2)
1. [UI artifact ownership](#topic-3)
1. [Replacement from another known message](#topic-4)
<!-- /contents -->

Status: persistence, runtime publication/recovery, owner/admin controllers,
reply forms, search and confirmed ticket-state controls are merged with their
required checks. Dedicated API/Desktop and restart acceptance covers those
flows, display choice, counterpart notices, automatic closure and original-input
cleanup. The shared local administrative profile entry and exact return are
verified in PR #36. Those checks did not cover full commercial profile data or migration.

Migration 12 binds a prepared navigation context to its frozen primary and
ordinary-fallback delivery plans. The primary edits a known card and then its
controls. Fallback sends the complete ordinary representation and a final footer
without buttons; its separate inert context may be bound only to the confirmed
footer message, followed by a control-markup job. One navigation token is never
moved from one Telegram message to another.

Once final fallback controls are confirmed, the loading context is retired in
the same transaction as display completion. Navigation Close and this transition
use one retirement helper. A delayed callback from the removed loading card
cannot remain valid alongside the final footer.

Only an explicit bad-request rejection of the primary allows the stored
fallback transition. A pending, uncertain, unrelated API rejection or timed-out
send is not permission to start a second representation. Exact known delivery
results, not a guessed message ID, authorize footer controls.

<a id="topic-1"></a>

## Explicit display choice

History controls also offer ordinary messages without requiring a failed native
API call. This choice uses the same frozen fallback plan, footer binding,
completion receipts and UI cleanup. It creates no native job. All original text,
entities, files, captions and chronological paging remain available; the choice
does not convert media into filenames or shorten messages.

The selected presentation is stored in the navigation context. Older, Latest,
Refresh, return from a cancelled lifecycle confirmation and the sender's saved
reply preserve it after application reconstruction. A compact-view action can
replace a complete ordinary view in its known footer; companion cleanup still
waits for the replacement's positive display receipt. Existing stored contexts
default to native presentation. SQL owns both button labels.

An explicit new choice does not recover an unknown send by resending it. The
stored publication and its uncertainty rules remain authoritative. API and
Desktop acceptance do not establish mobile rendering compatibility.

Dedicated runtime `6e0aef7` passed the ordinary-view API/Desktop rehearsal with
existing synthetic media. The ordinary choice survived a real restart, earlier
and latest paging, and returned to a compact card in its confirmed footer.
Returning to the exact filtered list cleaned ordinary companions. Owner history
excluded internal notes. Original history and FAQ rows were unchanged; no panel
or production resources were changed. Android/iOS rendering and media playback
were not part of this acceptance.

Completion requires the actual current binding and a complete primary or footer
control job. The application supplies the current actor and role. Exact accessible
public `(message_id, content_revision)` candidates are recorded in the same commit
as explicit publication completion. Automatic refresh retains its rendered
references but does not advance those display receipts. A partial send, stale card or abandoned operation
cannot clear unseen counters. A later album revision remains unseen when an
older frozen page finishes.

After successful native presentation, the unselected fallback is stopped before
it becomes background work. After successful fallback presentation, deletion of
the old known UI card is queued after the new footer is confirmed and bound.
This deletes a UI artifact only; original user input needs its own durable intake
and accessible-presentation proof. Unknown outcomes retain source messages.

Publication receipts deliberately outlive expiring navigation contexts. Their
tokens are validated against actual contexts at creation, but do not prevent
normal navigation expiry cleanup. Removing an expired view must not erase known
presentation proof or cause a failed global navigation purge.

The shared delivery layer can reconcile an expired inflight lease without
retaining permission to send new content. It records an interrupted new send as
ambiguous and does not resend it. Retrying a fixed-message edit still requires
current feature authorization. This prevents revoked access from leaving an
old unknown send permanently labelled as active.

Media-dense history pages also adapt by whole records to leave room for a
complete bounded delivery plan. The precise oldest retained record still leads
to all older history. No caption, file or message is shortened to fit the plan.

SQLite/transport regressions cover partial versus complete delivery, footer
binding, exact display revisions, wrong/revoked actors, stale views, unknown
outcomes, interrupted access, abandoned work, rollback of both queued plans,
navigation expiry and dense albums. Current tests drive the repository and
delivery runner and actual composed dispatcher. Dedicated live history, input,
notice and restart evidence is recorded in the support input and notification
documents. Independent-account and mobile acceptance remain outstanding.

<a id="topic-2"></a>

## Runtime and navigation

The dedicated application opens the owner's directory through the SQL support
menu label or `/support`. The shared administrative home delegates to the same
directory and history builders with a freshly authorized administrative actor.
An administrator viewing their own customer directory retains owner scope:
private notes are not exposed merely because that TGID also has admin rights.
The obsolete synthetic support demonstration no longer handles this route.

History state retains its directory token, filter, cursor and parent context.
Older pages contain whole messages in chronological order; Latest opens the
current tail. Back and Directory restore their saved sources after application
reconstruction. Callback resolution still requires the actor, chat, actual
message and current generation. Closed or superseded controls are inert.

`HistoryPublisher` shares actor locks with update intake. It starts bounded work
immediately and leaves unfinished plans for `PublicationWorker`. Application
construction starts neither tasks nor network calls; dispatcher startup and
shutdown explicitly own the worker. Recovery isolates an unexpected item failure
and reports only a deduplicated error class, without customer content or tokens.

When an ordinary fallback takes several requests, its original card shows
SQL-backed loading text and Cancel view. Cancellation stops further presentation
work and releases recorded bot UI artifacts. It does not close the ticket or
remove original messages. A previously ambiguous new send is never replayed to
make the interface appear successful.

<a id="topic-3"></a>

## UI artifact ownership

Migration 12 also records confirmed bot UI message ownership. Fallback companion
messages are collected from actual delivery receipts, not inferred ID ranges.
A replacement queues old companions only after its own complete display is
confirmed. Reusing the footer transfers ownership to the new view, so cleanup
cannot delete the newly rendered card. Ordinary directory return preserves that
same message ID while releasing old companions.

Cleanup uses fixed-target delivery jobs and the same actor lock. It rechecks
the actual current navigation binding before every delete. A target reused by
another live view is removed from the old cleanup plan instead of deleted.
Restart recovery also detects completed presentations superseded by another
binding, covering a crash between directory rendering and companion release.
An independently open history card remains valid and is not treated as an orphan.
User intake messages never enter this artifact table.

<a id="topic-4"></a>

## Replacement from another known message

Notification Open reuses a known notice message rather than the old history
message. After positive replacement completion, the old history's active
callbacks must be detached before cleanup. Its historical context stays
available for authorized Back restoration; detaching is distinct from closing
that context. A finished inline form bound to the same history is a related
generation. Active input and targets reused by unrelated views remain protected.

An explicit rejection of deleting a recorded history root queues a fixed empty
keyboard attempt. This does not claim that the old message was physically
deleted. Media companions without actions do not receive redundant keyboard
edits. The fallback rechecks current target ownership and uses finite shared
delivery retries. See [counterpart notifications](support-notifications.md) for subsequent integration of these replacement changes.
