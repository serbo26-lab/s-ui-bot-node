# Support presentation receipts

Status: the persistence layer is implemented and locally exercised. The runtime
publisher, recovery worker, companion-message cleanup and polling controllers
are still being integrated. These tables do not by themselves activate a new UI.

Migration 12 binds a prepared navigation context to its frozen primary and
ordinary-fallback delivery plans. The primary edits a known card and then its
controls. Fallback sends the complete ordinary representation and a final footer
without buttons; its separate inert context may be bound only to the confirmed
footer message, followed by a control-markup job. One navigation token is never
moved from one Telegram message to another.

Only an explicit bad-request rejection of the primary allows the stored
fallback transition. A pending, uncertain, unrelated API rejection or timed-out
send is not permission to start a second representation. Exact known delivery
results, not a guessed message ID, authorize footer controls.

Completion requires the actual current binding and a complete primary or footer
control job. The application supplies the current actor and role. Exact accessible
public `(message_id, content_revision)` candidates are recorded in the same commit
as publication completion. A partial send, stale card or abandoned operation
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
delivery runner directly; a complete live support workflow remains pending.
