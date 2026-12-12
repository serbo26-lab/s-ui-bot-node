# Support input forms

Migration 10 stores topic/message phases, navigation origin and the eventual
posting result. A prompt owns the shared `support.input` coordinator context;
it is not a ticket reservation and does not create an empty ticket. Creation
collects a plain-text topic and then one text message, attachment or media group.
Reply and internal-note entry start directly at the message phase.

Initial eligibility and final posting use the same creation gate. One-active
ticket, hourly creation, explicit closed-ticket reopening and text-only internal
notes retain the existing domain rules. A ticket created or closed elsewhere
after the prompt is checked again at submission. A final lifecycle rejection
cancels the form without saving its attempted input as a reply.
Its rejection retains both the rule code and the actual next permitted time,
when one exists; the interface does not have to invent a new cooldown estimate.

`SupportInputs` uses `InputCoordinator.begin/change/cancel`. Source Update IDs,
the private actor and the specific current context are rechecked on each change.
Ticket ownership and current administrator rights remain authoritative; stored
form state cannot preserve revoked rights. Replacing a form or entering another
feature cancels only the preceding context in the same transaction. An old
prompt cannot cancel its replacement. Commands and navigation still require
the existing runtime cancellation wiring.

The form lasts one hour and survives a process restart. Invalid or unsupported
input retains its current phase and advances source ordering, preventing a
queued repeat from becoming a later answer. A transaction-local savepoint rolls
back all attempted domain writes before accepting an invalid result or lifecycle
rejection. Unexpected storage errors roll back the whole coordinator transition,
so the same source update remains retryable.

The first accepted message commits its ticket/message, original source receipt,
counterpart notification intent, saved form, presentation intent and completed
input context together. Reading the saved form does not reactivate input.
`support_presentation_intents` records recoverable sender presentation work;
it does not assert Telegram delivery or authorize deletion by itself. The saved
form retains the submitted source message ID and exact navigation origin.

For albums, the first element uses the shared transaction-local album intake.
Later bound elements must route to `SupportAlbums.append` before generic current
input routing, even if another feature is now awaiting text. Unknown groups
continue through ordinary explicit-input routing. No completion timer is used.

The current message-workflow branch connects these forms to the shared input
router. Owner directories offer creation; open ticket pages offer Reply and
administrative pages offer an explicitly private note. One SQL-backed prompt
appears below the retained history card. Topic transitions and invalid input edit
that known prompt rather than filling the chat with copies. Cancel affects only
its specific form, so an old prompt cannot cancel a later input context.

Migration 13 links a saved form's presentation intent to one frozen history plan.
Publication selection, job creation and conditional source-card binding commit
together. A newer screen cannot be overwritten by sender recovery. Successful
display records completion and queues the confirmed prompt for UI-only cleanup.
Unknown fallback sends remain ambiguous; replaying the sender intent cannot
create a second delivery plan. Failure leaves the original accepted message and
ticket intact. The saved source message is never treated as a UI artifact.

Bound late album parts are dispatched before generic input routing. They enrich
their already accepted message without consuming a newer FAQ or support prompt.
The presentation worker finds an active displayed album whose content revision
advanced and republishes that page with its current controls. A newer ordinary
screen is not selected by that recovery query. There is no album completion
timer or guessed last file.

Original-input cleanup and counterpart notification delivery remain unfinished.
All repository fixtures are invented; production data and operational acceptance
records remain outside Git. Migration 12 is already deployed on the test host
and stays immutable. Migration 13 was subsequently deployed with runtime
`f76690b` and must also remain unchanged.

That dedicated runtime passed real topic/message creation with native bold
entities, a reply after service restart and an administrative private note.
All three saved forms had complete sender presentations; no current input
remained. Prompt cleanup was observed, original messages were retained, note
privacy was checked through an owner-scoped read and FAQ rows were unchanged.
Live incoming albums and mobile rendering remain unverified. Dispatcher tests
cover late album enrichment, unrelated input isolation and revision refresh.
