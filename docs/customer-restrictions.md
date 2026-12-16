# Customer bot restrictions

Status: connected candidate. Actual dedicated-bot acceptance remains required.
This is the existing administrative profile's bot-access action, not VPN
enforcement, a broadcast audience or a separate restriction administration menu.

## Administrative flow

The shared customer profile shows current bot access and the last change's
actor/time. An active block also shows its reason. Blocking a known customer
requires a reason, preview and explicit confirmation. Unblocking requires
confirmation. Both actions return to the same profile and preserve its original
ticket or directory context. Cancellation changes no access. Restart retains
the staged form; stale or concurrent decisions cannot overwrite newer state.

The profile's restriction action enters the shared input coordinator without
consuming its source update twice. Reason input and preview use the existing
text-form runtime. Reasons are bounded to 2,048 UTF-16 units so native Telegram
confirmations and complete profile cards fit their actual message limit. Reason
text is data; it is not interpreted as HTML or Markdown. All visible copy lives
in SQL, seeded without replacing existing values.

## Durable bot state

Bot migration 40 appends immutable restriction events and staged administrative
forms. It preserves migrations 1–39 and existing rows. It changes no panel
schema or client record. The customer is referenced through the single existing
registry, not copied into another identity store.

Confirmation checks the exact source revision and current administrator policy
inside a short bot transaction. The event, form receipt and input completion
commit together. Each command has one durable receipt; replay after a later
unblock cannot restore an older block. History retains the reason, actor and
timestamp after unblocking. Internal history reads are bounded and seek by the
last event revision.

Administrators are protected at both presentation and mutation boundaries. A
customer who becomes an administrator is effectively unrestricted while the
earlier event remains in history. Unknown targets cannot be registered merely
by a block command. Database failure does not fabricate unrestricted access.

## Incoming actions and money

The guard handles private Telegram messages and callbacks before customer
actions. A restricted customer receives the SQL notice; callbacks are
acknowledged without running their action. There is no change to native
`enable`, expiry, quota, credentials or subscription links.

Telegram `successful_payment` bypasses this guard. Provider HTTP callbacks,
polling, verified-money processing, application/recovery and outgoing delivery
workers do not pass through it. A block never deletes an order or confirmed
money, and is not an extra broadcast or direct-message recipient filter.

## Validation boundary

Focused local scenarios cover reason/confirmation/cancellation, contextual
return, same-message updates, persisted edits/restart, stale decisions, repeat
commands, administrator protection, concurrent domain commands, native Unicode
message bounds, incoming callbacks, successful-payment forwarding and failed
reads. Directly affected existing profile and directory checks are retained.
The upgrade checks earlier bot data and migration checksums.

Full Actions and strict Sonar are required on the final PR head. No production
or panel change, native VPN test, actual financial transaction or complete
stand acceptance is claimed by these local tests. The dedicated prototype now
has an explicit ordinary-test-participant allowlist, separate from administrator
roles; see [test intake](interface-prototype.md). Focused composed checks cover
default denial, nonparticipant denial, public FAQ/information/support, hidden
private notes, rejected administrator callbacks, owned cards, block and
unblock/restart without granting an administrative role. Actual ordinary-customer
restriction acceptance remains outstanding.
