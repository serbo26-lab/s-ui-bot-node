# Durable navigation

[English](navigation.md) | [Русский](navigation.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Publishing](#topic-1)
1. [Drafts and commercial commands](#topic-2)
1. [Lifetime and cleanup](#topic-3)
1. [Evidence](#topic-4)
1. [Input policy at destination registration](#topic-5)
1. [Preparing specialized content](#topic-6)
<!-- /contents -->

Reminder observations open from the existing administrative text directory.
`admin.reminders` contains the overview; `admin.reminders.queue` retains type,
record page and long-text page. Shared owner/admin checks, publication and parent
contexts keep refresh and return on the same message. These routes read current
panel facts and bot policy only; they do not enqueue or send reminders.

The Telegram application registers destinations with a shared callback
dispatcher. It resolves ownership, private chat, current message, expiry and
current role under the shared actor lock before entering a feature handler.
Administrative destinations declare their role independently of the stored
view flag. The application input-lifecycle hook ends an edit when navigating
elsewhere. Feature handlers retain domain-specific errors and publication
rules; network calls happen after database transactions have ended.

`NavigationRepository.origin` reads a historical return destination after
owner/role/expiry checks. This is intentionally separate from `resolve`, which
also demands the current message binding and a registered action. Loading an
origin never makes its old buttons current again.

Navigation stores one immutable serialized screen context per published card.
It records actor, private chat, bound message, route/version, screen parameters,
named action arguments, origin, role requirement and expiry. Search strings,
entity IDs and cursors stay in SQL. A callback is only
`nav:<24-character token>:<action>`; its maximum size is 53 ASCII bytes.

Tokens use 144 random bits. They are references, not bearer authorization.
Resolution checks actor, chat, exact message, current administrator status,
expiry, closed state, current message binding and action allowlist before
returning any parameters. Replacing a card's content supersedes its earlier
button references. Retrying an old binding cannot reactivate it. Its historical
context remains available as an origin for Back.
Unknown, unauthorized, malformed, closed and expired references share one
public failure. Unsupported state versions also fail without exposing their
payload. The feature dispatcher must additionally check the current route's
authorization and business policy before invoking a use case.

<a id="topic-1"></a>

## Publishing

1. Create a context for the actor, with typed feature parameters and named
   actions. `back` and `close` are reserved shared controls.
2. Send the card without live controls. Bind the returned message ID to the
   context. Binding is idempotent for that same message and cannot be moved.
3. Attach its controls only after binding succeeds. A context cannot be used
   while publication is incomplete. If sending has an unknown outcome, do not
   publish an unbound context or guess a message ID.

For replacement of an already-known message, bind the replacement context
before editing its body, then attach its new controls after that edit succeeds.
This invalidates old references even when the edit response is lost. The
screen publisher and actor lock pool implement this lifecycle for adopted
features. An unpublished replacement can be recovered by reopening the menu.

All interactive cards expose Close. Back is available only with a real origin.
Following Back loads the origin's saved route, selection, filter, search and
page, then reads current feature data and rechecks access. Rename or status
changes do not make a saved stale business snapshot authoritative. A missing,
closed or expired origin produces a recoverable stale-view response, not a
guess at another user's context. Contexts survive service restart without FSM
memory or a global current-page variable.

Close only invalidates a display context. The presentation layer then removes
the card or disables its controls. Closing a payment card must not cancel an
invoice, refund money, revoke access or delete an order. Those are separate
explicit domain actions with their own confirmation and idempotency.

<a id="topic-2"></a>

## Drafts and commercial commands

Navigation does not consume callbacks and does not provide exactly-once
execution. Repeated read actions are valid. A mutating action must reference
an immutable draft/order ID and expected revision; its use case rejects a
superseded draft and recovers a repeated command durably. Starting another
editing or reply workflow must close the old input context in that feature's
own transaction. A callback must never resolve to the latest mutable draft.
No database transaction is held while contacting Telegram or a provider.

<a id="topic-3"></a>

## Lifetime and cleanup

Default lifetime is seven days; callers may choose one second through thirty
days. Cleanup deletes expired views in bounded batches (200 by default, at most
1,000). Origins have no cascading foreign-key deletion: expiring one origin
must not turn a bounded cleanup into an unbounded update of live descendants.
Descendants retain their opaque origin reference and handle its absence as a
stale return path. They can still be closed independently.

State is limited to 8,192 UTF-8 bytes and contains JSON values only. Do not put
subscription URLs, API credentials, attachments or whole drafts into it. State
and action arguments are excluded from object representations. SQL migration 3
adds navigation without changing the checksums of migrations 1 and 2.

Each message has one current context. Its binding cascades when that context
expires; the unique token constraint limits this to one binding per view.
Publication and Close must also be serialized per message by the runtime,
including Telegram I/O. Database checks protect stale callbacks but cannot
serialize an external message edit against an already-running delete request.

<a id="topic-4"></a>

## Evidence

Tests cover restart-safe returns, owner/chat/message isolation, role revocation,
expiry, incomplete publication, idempotent binding, unknown actions, closing,
immutable old-draft references, schema-version rejection, bounded cleanup,
token collision failure and concurrent contexts. Runtime publication and the
Telegram stale-view response are verified when a feature adopts this boundary;
the standalone store does not claim that existing prototype callbacks use it.

<a id="topic-5"></a>

## Input policy at destination registration

`NavigationController.register` declares whether a destination retains current
input for all its actions (`preserves_input`) or starts input for specific
actions (`input_actions`). Other navigation invokes the common cancellation
hook with the real source Update ID. The hook contains no feature route names.
Closing an unrelated card does not cancel current input; a prompt's own Close
handler remains responsible for cancelling its exact feature reference.

Input-start actions skip the preliminary cancellation hook because their
coordinator operation replaces input atomically with the new feature state.
Authorization and current message binding still run before policy selection or
handler dispatch. A retained input policy cannot grant administrator access.
The registered action set is copied, so later caller mutation cannot change it.

FAQ uses this registration metadata for its edit prompt and input-start actions.
Its existing input ownership, restart, stale-update and menu-cancellation
regressions remain the acceptance boundary. New features declare their own
metadata instead of adding another conditional to the composition root.

<a id="topic-6"></a>

## Preparing specialized content

`ScreenPublisher.prepare` validates registered controls and persists an inert
navigation context without Telegram I/O or a message binding. A specialized
publisher can first persist its complete delivery plan and only then activate
the known target binding. `markup` creates the same opaque callback controls
used by ordinary screens. An unbound prepared view cannot authorize a callback.
The ordinary `show` path retains its complete-message size check and binding
sequence and uses these shared helpers internally.

`remember_return` attaches a prepared return target to an already known,
currently authorized source message without replacing its active binding.
It does not claim that the return screen was displayed. Actor, chat, role,
expiry and the current source are checked in the transaction. A specialized
publication source can then bind its selected history plan atomically, retaining
that directory target for Back. The stored return context cannot authorize a
callback until it is explicitly made current by a later screen publication.
