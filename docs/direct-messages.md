# Administrative direct messages

This function sends one administrator-confirmed text message. It is separate
from support tickets, broadcasts and technical panel access. It does not create
a conversation, new user registry, segment, schedule or message-history screen.
Images, albums and URL action buttons are outside the agreed scope.

## Recipient and text

Use the existing customer registry for exact, case-insensitive username lookup,
with or without `@`. Ambiguous stored names require explicit selection of a TGID;
never pick the first match. A positive numeric TGID is accepted without a
customer row or subscription. Telegram still decides whether that private chat
is reachable. Lookup does not fabricate a customer identity.

After selection, the numeric ID is fixed. A later username change does not
redirect the message to a different person. The administrator sees the recipient
before entering text and again in the formatted preview. Editing requires a
fresh preview revision; an earlier confirmation cannot send its replacement.

The form accepts native text/entities, up to 4,096 UTF-16 units. Existing text
rendering and the shared input coordinator preserve formatting and update
ordering. Cancel or opening another input operation retires unconfirmed work.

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

The core transaction/delivery scenarios are tested. Administrative routing and
actual dedicated-bot acceptance are still being connected; this document does
not claim a completed user function or production readiness.
