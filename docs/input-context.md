# Durable input coordination

`interaction.InputCoordinator` owns one current input context per Telegram
actor. A context stores an opaque feature reference, a phase and an expiry;
message bodies, file IDs and credentials stay in their domain repositories.
`awaiting=False` keeps a preview attached to its feature without accepting
unsolicited messages. Finishing removes the context. Starting another feature
cancels the exact previous reference, including a preview.

Each feature registers a connection-scoped cancellation hook at composition.
Begin, capture/transition, cancellation and their domain changes use the same
`BEGIN IMMEDIATE` transaction. Hooks and operations may only perform local
database work. Telegram delivery, panel calls and other network work happen
after commit. A failed operation or cancelled coroutine rolls back domain
state, input ownership and ordering together. Current authorization remains
the responsibility of the application handler at every entry point.

## Source ordering

Use the real `Update.update_id` injected by aiogram, not the message ID of the
card being edited or a generated counter. A callback on an old card can start
a new input after a message already in the update queue. Comparing just those
message IDs would allow that old message to answer the new prompt.

The coordinator rejects updates at or below the last committed source ID.
The caller also supplies the context obtained during routing; a different
context cannot capture an event routed to the previous one. Transition hooks
receive the authoritative current context, not the caller's cached fields.
Domain source-message receipts and revision checks remain necessary; this
coordinator is not a payment or notification idempotency service.

An actor cursor remains after finish/cancel so a delayed callback cannot start
an older workflow once the current one is gone. It is valid for 24 hours,
matching Telegram's maximum update retention. Context lifetimes are bounded
to that interval. Telegram may randomize the next ID after a week without
updates, so a permanent high-water mark would incorrectly lock out that user.
See the official [Update and intake definitions](https://core.telegram.org/bots/api#update).

## Schema and compatibility

Migration 7 adds `input_contexts` and `input_cursors`. It adopts existing active
FAQ input/preview drafts using their current ID, reference, phase and lifetime.
Their text, entities, revision, target and return token are unchanged. The
unknown historical update boundary is recorded as zero; the migration does
not invent source events or create cursors. The next real update establishes
ordering. Domain message watermarks continue protecting those drafts.

A removed feature is not routable. A new registered feature can replace its
orphaned context without attempting to execute a stored function name. Domain
data is retained when no cancellation hook is registered. Runtime composition
must register all supported features before accepting updates.

## Current acceptance

This PR supplies the shared primitive and migration only. Existing Telegram
FAQ handlers have not yet switched to it; support forms are also pending.
Tests cover restart, exact-reference cancellation, cross-actor isolation,
queued/repeated updates, concurrent entry, rollback, expired and removed
features, post-finish cursors, weekly ID randomization and migration of a
formatted unpublished FAQ preview. UI acceptance is a separate follow-up.
