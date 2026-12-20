# Administrative direct messages

[English](direct-messages.md) | [Русский](direct-messages.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Recipient and text](#topic-1)
1. [Confirmation and delivery](#topic-2)
1. [Administrative route](#topic-3)
1. [Dedicated-bot acceptance](#topic-4)
<!-- /contents -->

This function sends one administrator-confirmed text message. It is separate
from support tickets, broadcasts and technical panel access. It does not create
a conversation, new user registry, segment, schedule or message-history screen.
Images, albums and URL action buttons are outside the agreed scope.

<a id="topic-1"></a>

## Recipient and text

Use the existing customer registry for exact, case-insensitive username lookup,
with or without `@`. Ambiguous stored names require explicit selection of a TGID;
never pick the first match. A positive numeric TGID is accepted without a
customer row or subscription. Telegram still decides whether that private chat
is reachable. Lookup does not fabricate a customer identity.

Public service accepts a reachable positive numeric ID outside the registry.
The dedicated prototype allows delivery only to configured administrators or
test participants. The runtime checks the recipient at confirmation and again
before sending, including after a restart. Removing a participant retires
unstarted requests and preserves ambiguous results.

After selection, the numeric ID is fixed. A later username change does not
redirect the message to a different person. The administrator sees the recipient
before entering text and again in the formatted preview. Editing requires a
fresh preview revision; an earlier confirmation cannot send its replacement.

The form accepts native text/entities, up to 4,096 UTF-16 units. Existing text
rendering and the shared input coordinator preserve formatting and update
ordering. Cancel or opening another input operation retires unconfirmed work.

<a id="topic-2"></a>

## Confirmation and delivery

Bot migration 37 adds an operational form/confirmation table. It changes no
panel database, schema, client or API. Earlier bot migrations remain immutable.
Confirmation freezes one ordinary Telegram text request and its job in the same
SQLite transaction as the form's saved receipt. Repeated/concurrent confirmation
returns the same operation. Confirmed work outlives the editing deadline and
navigation expiry; expiry does not discard an authorized send.

Delivery uses the existing receipt store and ambiguity-aware runner. A known
rate-limit response may retry after its interval; a refused request is terminal.
A timeout, interrupted in-flight send or unknown result is not resent blindly.
Neither a repeated button nor restarting the process invents a second operation.
Administrator authorization is checked before enqueue and each attempt. Revoked
authorization retires unstarted work without erasing an ambiguous prior result.

A confirmed send remains successful if updating its result card fails. Delivery
outcome and interface presentation are distinct facts. Telegram provides no
general exactly-once send API: an ambiguous result stays explicit instead of
being reported as a definite failure or retried as a new send.

<a id="topic-3"></a>

## Administrative route

Open the administrative home and choose the SQL-labelled direct-message entry.
The same editable card proceeds through recipient search, optional ambiguous-name
selection, text input, paginated formatted preview and the delivery result.
Cancel returns to the administrative home. Closing or another input operation
retires unconfirmed work; neither can undo an already authorized send.

The delivery worker starts and stops through the existing dispatcher lifecycle.
It scans a bounded batch of due direct-message jobs every two seconds. Refreshing
a saved result uses the same durable job, not a new message or confirmation.
The current administrator check applies to navigation, input, confirmation and
each attempt. Callback navigation stores form references and keyset positions;
text stays in the bot's form and frozen delivery records.

<a id="topic-4"></a>

## Dedicated-bot acceptance

Revision `bed0951` passed 2,580 Linux CI cases at 95% coverage, both required
checks, an OK Sonar gate and zero unresolved findings. Its direct schema-36
upgrade added only the bot's form table. The live rehearsal used an isolated
copy of the dedicated bot database, preserving the previous subscription
rehearsal's original database and configuration.

Actual Telegram Desktop actions verified numeric recipient lookup, native bold
formatting, preview, replacement text, service restart and refresh of that exact
preview. Confirmation delivered the final text with formatting. The same card
showed the stored confirmed result; repeated refresh retained one send. Returning
restored the administrative origin in the same message.

A numeric identity absent from the customer registry was accepted. An attempt
to message the test bot itself produced a terminal Telegram rejection, displayed
it explicitly, and was not retried by refresh. No unrelated recipient was used.
Exact case-insensitive lookup selected the existing numeric identity. Two
invented, lookup-only identities with one stored username required explicit
TGID selection; cancellation sent nothing. Cancelled forms had no delivery job.

The saved rehearsal contains one confirmed send and one rejected attempt, each
with one request. All test-panel client values and its complete schema remained
unchanged. Payments were disabled. This function has no panel dependency or
panel write. Mobile/display variants and whole-product production readiness
remain separate acceptance work.
