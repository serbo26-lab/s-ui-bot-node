# Support input forms

[English](support-input.md) | [Русский](support-input.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Reply destination and album privacy](#topic-1)
1. [Posting and recovery](#topic-2)
1. [Inline reply controls](#topic-3)
<!-- /contents -->

New forms open directly at the message step. One explicit action accepts one
text, attachment or media group. It owns the shared `support.input` context
and creates no empty ticket. The first accepted text or caption supplies a
short local subject. For a hidden span, URL, contact, long number or absent
caption, the subject uses a generic SQL label. No external service sees this
derivation. The stored body and its entities are independent of this preview.

A topic already in progress on an older installation can finish normally.
Migration 10 retains that phase and the existing subject. The SQL editor still
addresses the legacy prompt. Historical subjects and search stay intact.

<a id="topic-1"></a>

## Reply destination and album privacy

A public operator reply requires confirmed delivery of the exact controls
for the active form and private chat. A Telegram message dated at or before
that acknowledgement is rejected. Telegram uses whole seconds. A very fast
reply may require resending after checking the current mode. An explicit
reply to another card or external chat cannot become an input on this one.
The failure leaves the valid form available. The bot stores no draft body
from a rejected reply. Migration 65 records rejected album identifiers so
late parts cannot enter a newer form, including after a restart.

The note and reply controls retain distinct labels on validation errors.
The operator ticket uses singular status labels from `support.history.status.*`.
The directory filter labels remain plural.

To leave a note, choose the private control on the current ticket. An
unquoted message belongs to the single current form. Before enabling a public reply the bot removes active keyboards of
cancelled or saved private note forms on other cards in that operator chat.
When saving or cancelling a note, the bot first confirms that Telegram
removed the note controls. A failed history refresh cannot orphan a private
label on a card that the bot already considers a new public screen.
An uncertain edit blocks the public mode. Open the intended ticket and
retry. The original conversation remains in history.

<a id="topic-2"></a>

## Posting and recovery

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

The shared input router connects the forms to owner creation, public replies and
explicitly private administrative notes. New tickets use
one SQL-backed prompt because no history exists yet. Topic transitions and
invalid input edit that known prompt. Reply and note control changes are
described below. Cancel affects only its specific form, so an old prompt cannot
cancel a later input context.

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

Original-input cleanup uses separate accepted-source ownership and accessible
presentation proof; see [support-input-cleanup.md](support-input-cleanup.md).
Counterpart delivery and incoming refresh are described in
[support-notifications.md](support-notifications.md).

<a id="topic-3"></a>

## Inline reply controls

A public operator reply requires confirmed delivery of the controls for the
same actor, origin, current form, message and active navigation token. A crash
after the new form was stored but before its controls were delivered cannot
turn an unrelated draft into a customer-visible answer. The attempted text
is discarded with a warning. A retry needs a new message. A private note
always uses its own text-only mode and never creates a public notice.


Reply and internal-note input stay on the confirmed history message.
Only its lower keyboard changes to an SQL-backed input instruction, Help and
Cancel. History text and media are not re-sent or replaced by a prompt. New-ticket
message intake retains its separate initial prompt because no history
exists yet. Input remains one-shot and is never enabled merely by viewing a ticket.

Fixed-target markup jobs are persisted before I/O and recover through shared
delivery leases. Their exact form, current navigation binding, role and expiry
are checked before delivery. A saved reply may replace its original source or
that form's own inline controls, never an unrelated newer screen. Cancellation
restores the original history parameters. Ordinary-history companions stay
owned while inline input is active and until a replacement is confirmed.

An administrator answering their own customer ticket keeps the scope of the
entry screen. Posting still records a user message and does not start the
48-hour administrator-reply deadline. An owner-scoped entry never gains note
visibility just because the actor is also a configured administrator.

Code revision `b980ca2` passed required CI/Sonar and dedicated API/Desktop
acceptance. The same history message retained its body during input, survived a
real restart, accepted one public reply, and restored ordinary controls. Starting
and cancelling a note added no message. SQL confirmed one completed sender
presentation, preserved pre-existing history and FAQ, and finished input. The
test panel was unchanged. This does not yet authorize deleting original input
or establish mobile/independent-account acceptance.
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

Runtime `1568199` also passed a live incoming-message rehearsal during reply
input. The body changed, a separate counterpart notice arrived, and the same
form, input context and keyboard remained current with an unseen count. A real
restart retained that state and one submitted answer was saved and presented.
This does not authorize removal of original input or prove mobile behavior.
