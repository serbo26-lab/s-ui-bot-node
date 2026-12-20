# Administrative broadcasts

[English](broadcasts.md) | [Русский](broadcasts.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Functional scope](#topic-1)
1. [Audience boundary](#topic-2)
1. [Implementation status](#topic-3)
1. [Connected draft and delivery flow](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Functional scope

The agreed flow accepts text or one photo with an optional caption, preserves
native Telegram entities and media references, presents the actual outgoing
content separately from its controls, and supports up to eight URL buttons in
individual rows. The administrator chooses an audience, reviews its count and
warnings, edits or cancels the draft, then confirms once. Result counts describe
Telegram API acceptance, rejection, uncertainty and skipped work, not reading.
There is no scheduler, campaign builder, additional media type or history UI.

<a id="topic-2"></a>

## Audience boundary

The four audiences are active paid access, active genuine new trials, their
deduplicated union and all known users. Paid is the default. Administrators are
excluded. Access populations use current enable/expiry and validated markers or
new-grant correlation; paid traffic volume is not an access-expiry condition.
Unmatched native clients and old trial records do not become managed access.

All-known reads the existing bot customer registry and excludes known unreachable
recipients. Access audiences retain those recipients and show an explicit
availability warning. A warning must never be labelled as an exclusion. Native
owners outside the known-user registry can still satisfy an access audience;
native ownership alone does not insert a customer row. Missing or conflicting
observations cannot be presented as a successful empty population.

`ActiveAccessSource` shares paid/trial selection with the existing administrative
user directory. It only requests sources needed by the selected audience and
rechecks the commercial marker basis after the complete observation. Known-only
selection does not require the panel. It introduces no panel storage or API.

<a id="topic-3"></a>

## Implementation status

The audience rules and shared access observation are internal implementation
work. Known-user availability extends the existing bot customer registry with two
nullable timestamps in bot migration 45. A confirmed forbidden new send
records unreachability; a confirmed new send or later real private interaction
restores availability. Older observations cannot overwrite newer facts. Generic
bad requests, uncertain network results and fixed-message edits do not mark a
customer unreachable. Receipt and availability updates commit together through
the existing delivery lease check. An unknown numeric recipient is not inserted
as a known user by an outbound attempt. Applied migrations 1–46 are immutable.

Input extraction and the shared native outgoing message plan are implemented.
They accept text or one ordinary photo, retain the largest existing Telegram
photo reference and all native text entities, reject albums/other media, and
validate up to eight labelled URL buttons without fetching destinations. Preview
and user delivery call the same planner with different recipient IDs. Shared
text/caption splitting preserves long content and places URL buttons on its last
part; no media is downloaded to local storage.

<a id="topic-4"></a>

## Connected draft and delivery flow

The composed administrator menu now opens one owner-bound draft. The shared input
coordinator and form sessions handle capture, field replacement, audience changes,
cancellation, update ordering, expected revisions and saved-operation replay.
Returning from a field edit can retain its original value. Changing another
feature cancels unconfirmed input through the existing lifecycle.

Bot migration 46 appends draft and recipient-receipt tables. Native
previews use the shared delivery runner, frozen payload and bound draft revision.
The separate control card enables confirmation only after every preview part has
a verified receipt. An uncertain preview is not retried automatically. A
changed message or URL-button set receives a new preview revision. Audience-only
changes and refresh revalidate recipients while retaining the same content
preview receipt, so they do not append duplicate samples or retry an uncertain
preview. Control revisions still change and old controls cannot confirm the
replacement audience.

Confirmation rereads the selected audience and requires equality with the shown
selection. Changes require another review; read failure prevents confirmation.
The shared form transaction freezes recipient jobs and stores the save receipt
together. Repeated confirmation cannot enqueue another operation. The background
worker uses existing shared leases, attempt limits, known rate-limit backoff and
unknown-result handling. It checks sender authorization, current administrator
exclusion, test-recipient permissions and restrictions before API entry. Newly
known-unreachable users are skipped in all-known, while access-audience warnings
retain their agreed meaning. It never silently adds recipients after confirmation.

Each worker pass advances at most sixteen recipient requests. Long messages keep
their per-part receipts; an uncertain later part cannot cause the complete plan
to restart. Result counts derive from those receipts, distinguishing pending,
fully sent, rejected, skipped and uncertain recipients. Refresh reads saved results
without sending again; a result-card edit failure cannot undo confirmed work.

Native and Telegram state cannot commit atomically. The final external mutation
window is not an exactly-once or recipient-read guarantee. All durable operation
state belongs to the bot; the panel schema and behavior are unchanged.

F25 is Connected in this candidate. Focused composed checks cover text/photo/URL
flow, repeated/stale confirmation, changed and failed audiences, cancellation,
restart, role loss, allowed-recipient boundaries, known rate limits, partial and
uncertain sends, concurrent workers and migration preservation. The assembled candidate and preview-reuse correction passed full Actions and
strict Sonar with zero unresolved issues. Combined actual Telegram/stand checks
accepted native formatting, audiences, administrator exclusion, URL input,
restart and cancellation. The correction retained one preview across audience
changes/refresh and created a new verified preview after a URL change. Original
bot configuration/content and native clients/schema/service were preserved.
Successful nonadministrator text/photo delivery still needs the second
authorized test actor; F25 remains Connected. Production is unchanged.
