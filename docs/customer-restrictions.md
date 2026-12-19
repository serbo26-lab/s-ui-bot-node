# Customer bot restrictions

[English](customer-restrictions.md) | [Русский](customer-restrictions.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Administrative flow](#topic-1)
1. [Durable bot state](#topic-2)
1. [Incoming actions and money](#topic-3)
1. [Validation boundary](#topic-4)
<!-- /contents -->

Status: verified on the dedicated stand at the bot-access boundary.
This is the existing administrative profile's bot-access action, not VPN
enforcement, a broadcast audience or a separate restriction administration menu.

<a id="topic-1"></a>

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

<a id="topic-2"></a>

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

<a id="topic-3"></a>

## Incoming actions and money

The guard handles private Telegram messages and callbacks before customer
actions. A restricted customer receives the SQL notice; callbacks are
acknowledged without running their action. There is no change to native
`enable`, expiry, quota, credentials or subscription links.

Telegram `successful_payment` bypasses this guard. Provider HTTP callbacks,
polling, verified-money processing, application/recovery and outgoing delivery
workers do not pass through it. A block never deletes an order or confirmed
money, and does not filter direct-message recipients. The integrated broadcast and reminder workers independently check the recipient's restriction before delivery. A blocked customer cannot start a new purchase, renewal or change through an already open review.

<a id="topic-4"></a>

## Validation boundary

Actual acceptance completed on the checked dedicated runtime `5daca72`, which
includes this restriction component. The earlier reason/cancel, persisted
confirmation, confirmed block/unblock and exact directory return were followed
by the ordinary-participant phase. A current administrator's profile showed
protection and no restriction control. The ordinary participant received the
restriction notice for a real message and the restriction alert for a real
callback. The block survived a real bot restart and another message attempt.

After the fixture block was lifted, an old administrator callback was rejected
without an administrator role, while the existing owned paid subscription card
opened through the native API. Original roles were restored and the actual
administrator menu reopened. The private rehearsal finished with both targets
unblocked, native clients/full schema/service and the previous bot profile
unchanged. Temporary participant-role changes were explicit test fixtures,
not evidence of a second human operator. No native VPN or financial transaction
is claimed; successful-payment forwarding is covered by the composed guard
tests, while payment application has its own acceptance boundary.

Revision `35bd8f3` passed 2,744 Linux Actions cases at 95% coverage, both
required checks and strict Sonar with zero unresolved findings and an OK gate.
It was deployed only to an isolated dedicated-bot profile. The offline upgrade
from bot schema 38 to 40 preserved all 65 earlier tables, existing data, content
and migration checksums. Earlier test profiles, native panel clients, the full
panel schema and the running panel service were preserved.

Actual Telegram acceptance covered reason preview/cancellation without an
event, a preview surviving a real bot restart, confirmed block, confirmed
unblock and return to the same user-directory page. Exactly two synthetic
customer events were recorded. The ordinary-participant phase was interrupted
by concurrent desktop activity before its acceptance. Original administrator
roles were restored and temporary fixture restrictions cleared. This does not
establish complete F24 acceptance.

The rehearsal exposed an obsolete availability note and an unblock preview
instruction that assumed a reason had been entered. Fresh SQL seed defaults
are corrected. Existing SQL content is never overwritten by startup or upgrade.
Only the isolated development profile's two exact, unedited seed values were
explicitly configured through revisioned content updates; the previous profile
and any edited, empty or deleted values were preserved.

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
restriction acceptance is recorded above.
