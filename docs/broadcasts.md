# Administrative broadcasts

## Functional scope

The agreed flow accepts text or one photo with an optional caption, preserves
native Telegram entities and media references, presents the actual outgoing
content separately from its controls, and supports up to eight URL buttons in
individual rows. The administrator chooses an audience, reviews its count and
warnings, edits or cancels the draft, then confirms once. Result counts describe
Telegram API acceptance, rejection, uncertainty and skipped work, not reading.
There is no scheduler, campaign builder, additional media type or history UI.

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

## Implementation status

The audience rules and shared access observation are internal implementation
work. Known-user availability extends the existing bot customer registry with two
nullable timestamps in pending bot migration 45. A confirmed forbidden new send
records unreachability; a confirmed new send or later real private interaction
restores availability. Older observations cannot overwrite newer facts. Generic
bad requests, uncertain network results and fixed-message edits do not mark a
customer unreachable. Receipt and availability updates commit together through
the existing delivery lease check. An unknown numeric recipient is not inserted
as a known user by an outbound attempt. Applied migrations 1–44 are unchanged.

Input extraction and the shared native outgoing message plan are implemented.
They accept text or one ordinary photo, retain the largest existing Telegram
photo reference and all native text entities, reject albums/other media, and
validate up to eight labelled URL buttons without fetching destinations. Preview
and user delivery call the same planner with different recipient IDs. Shared
text/caption splitting preserves long content and places URL buttons on its last
part; no media is downloaded to local storage.

Persistent draft/preview coordination, confirmation, delivery/result flow and composed Telegram routes are not
yet implemented. No broadcast sender is active and no live acceptance is claimed.
F25 remains Not started until the actual function is assembled. This block uses
small commits and focused local checks; full CI/Sonar and one combined live
acceptance apply to its completed candidate.
