# Support counterpart notifications

[English](support-notifications.md) | [Русский](support-notifications.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Open and return context](#topic-1)
1. [Incoming history and ongoing input](#topic-2)
1. [Verification](#topic-3)
<!-- /contents -->

Code revision `1568199` passed full CI, SonarCloud, an OK quality gate and zero
unresolved findings before dedicated API/Desktop deployment. Audience resolution,
frozen delivery plans, confirmed controls, replacement/Open, incoming refresh
and actual restart were verified. Migration 14 is deployed on the test runtime
and is immutable. Final documentation checks and PR merge remain required.

Public messages already commit a delivery intent with their original history.
An intent resolves its recipient plans once. Administrative plans exclude the
message sender; owner plans must match the ticket's owner. Internal notes are
never eligible. The automatic-closure intent remains owner-only. Configured
administrative membership and current access are application responsibilities,
checked again before each eventual Telegram attempt.

Audience resolution, each recipient's notice record and its frozen send job
commit in one SQLite transaction. A concurrent or repeated resolution returns
the selected plans without adding another send. Resolving an empty audience is
explicit and does not backfill later administrators. Changed/forged source
data, inconsistent or expired navigation contexts and partial plan writes fail
without publishing a resolution receipt.

Initial sends contain no active controls. A known send result is required before
binding the prepared context and queuing its frozen keyboard. Delivery jobs retain
original entities and complete bounded notification copy. Recipients, payloads
and opaque references are excluded from object representations. Feature recovery
uses the shared first-incomplete-step predicate before applying its batch limit.

A confirmed keyboard precedes the current-notice commit. Only then may an older
known notice be retired and queued for empty markup followed by deletion. A
notice already converted into another current view is treated as opened; it is
not deleted as an old notification. A delayed older job cannot displace a newer
confirmed notice. Unknown new sends retain ambiguity and the previous current
notice. Access denial does not falsely finalize a live send lease; expired
uncertain work must first be reconciled by the shared ledger.

The publisher resolves current administrative recipients, rechecks access and
ticket ownership before each API attempt, and delivers through shared actor
locks and leased jobs. A fresh public reply still sends a new notice if its
history is already displayed. Cleanup checks the actual current binding again;
a target reused by another view is removed from cleanup work. None of these
notification results advance displayed-message receipts.

<a id="topic-1"></a>

## Open and return context

Open converts the confirmed notice message through the same complete history
publisher used by sender replies. A typed publication-source boundary selects
and binds one plan in the publication transaction. Saved forms and notices
provide their own source checks; there is no parallel history renderer.

The directory return target is prepared on that known notice message without
changing its current controls or claiming that the directory was displayed.
Only the selected history transaction replaces the active notice generation.
The opening publication and directory reference persist on the notice. A crash
or unknown fallback send cannot create a second opening plan on replay.

The previous history's presentation and directory filter are preserved when
available; Open always selects the latest messages. Owner notices retain owner
scope even for recipients who are globally administrators. The old history is
detached and cleaned only after the new display is confirmed. Close dismisses
the alert without ending a separate ongoing reply; Open follows the normal
navigation exit policy for one-shot input.

Seven composed callback cases pass: same-message conversion and directory
return, owner privacy, filtered-source replacement, unknown ordinary-send
restart, transaction rollback, another administrator's rejected callback and
closing an alert during an active reply. Existing sender/inline regressions
also pass after introducing the shared source boundary.

<a id="topic-2"></a>

## Incoming history and ongoing input

A confirmed native history can be edited automatically when its ticket or a
displayed album revision changes. The replacement selects one frozen plan and
compares the exact active source in the publication transaction. Recovery
resumes that plan rather than selecting another one. The rendered page retains
its directory, position and role. An unsupported body is left intact; a rejected
automatic native edit never starts an unsolicited multi-message fallback.

Automatic presentation retains exact accessible rendered-message references but
does not advance displayed-message receipts. A new counterpart notice is still
sent. Opening history explicitly advances only the records actually presented;
notifications never claim a Telegram read receipt. If those records have already
been explicitly displayed when a queued notice resolves, SQL copy omits the
zero unseen count without suppressing the event.

While a reply or internal note is being entered, the form token, input context
and original history remain unchanged. A persisted fixed-target native edit
uses the current form's confirmed frozen keyboard. Each attempt rechecks the
form, ticket, actor, role, expiry and actual navigation binding. A pending edit
finishes or reaches a terminal result before another revision is selected.
Cancellation or unrelated navigation stops obsolete unsent edits. Late album
parts refresh the same logical message without generating another notice.

A source that cannot be edited automatically is recorded as checked for that
ticket revision. This scheduling cursor is separate from delivery and display
receipts; it does not mark a message as shown. Skipped sources cannot fill the
first bounded batch indefinitely. A later ticket revision or explicit new view
can be considered again.

Ordinary history consists of multiple independently sent messages and is kept
intact during incoming events. Its notice offers the existing complete Open
path. It is never silently replaced with a shortened native rendering, and an
automatic edit does not create another footer or discard files.

<a id="topic-3"></a>

## Verification

The final code head passed 834 tests in CI at 95% coverage. Local verification
also passed 112 composed compatibility cases and a later set of 31 publication
and refresh cases. Tests cover current roles, owner isolation, private notes,
out-of-order controls, unknown new sends, frozen-plan recovery, target reuse,
rollback, late albums, bounded scheduling and unseen preservation.

Dedicated API/Desktop acceptance opened an actual notice in its known message,
began a reply, injected a synthetic counterpart message and confirmed a new
alert plus updated history without changing the form or clearing unseen state.
An actual service restart retained that input; one reply was then saved and
presented. Opening the newer alert replaced the prior history. Owner-scoped Open
excluded a stored internal note even though the same test actor had global
administrator rights. The real background worker closed a due synthetic ticket
and delivered an owner-only closure notice. Another restart produced no duplicate
closure notice. Directory return, original history and FAQ were preserved.

The initial deployment and controlled restarts had zero automatic restarts. The
test panel was unchanged, and the synthetic tickets were closed afterward.
Operational identities and receipts remain outside Git. Mobile rendering and
independent-account acceptance remain separate work. Original-input cleanup has
its own [proof protocol and acceptance](support-input-cleanup.md); notification
delivery by itself never authorizes source deletion.
