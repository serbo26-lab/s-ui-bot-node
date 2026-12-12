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

Presentation, original-input cleanup, notification delivery and polling routers
are subsequent application work. This component does not send messages or
delete originals. All repository fixtures are invented; production data and
operational acceptance records remain outside Git.
