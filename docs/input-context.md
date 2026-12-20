# Durable input coordination

[English](input-context.md) | [Русский](input-context.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Source ordering](#topic-1)
1. [Schema and compatibility](#topic-2)
1. [Telegram and FAQ integration](#topic-3)
1. [Support adoption](#topic-4)
<!-- /contents -->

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

<a id="topic-1"></a>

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

<a id="topic-2"></a>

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

<a id="topic-3"></a>

## Telegram and FAQ integration

`ActorIntake` serializes the whole private update before asynchronous customer
observation and routing filters. A quick answer waits until the preceding
prompt commits and is published. Taking a lock only inside the final handler
would let the input filter observe no active prompt and lose that answer.
Locks are reentrant only for their owning asyncio task; child tasks still
wait. Different actors remain independent. Ownership and waiter references
are released on cancellation and error.

Navigation carries the real aiogram `event_update.update_id` into the resolved
action. `CurrentInput` routes a durable context snapshot into each feature's
handler. Commands and SQL main-menu labels cancel the previous feature through
the common middleware. An older queued command is ignored. The FAQ adapter
performs its existing domain operations inside coordinator transactions; no
nested transaction or alternative text store is introduced. Invalid input
advances the ordering cursor while keeping the prompt and draft unchanged.
Saving ends input in the same commit that publishes the document. An obsolete
FAQ close action cannot cancel another feature's current context.

The shared primitive merged in PR #15. At that point FAQ routing was planned for the next PR and support forms were pending. Tests cover restart, exact-reference cancellation,
cross-actor isolation, queued/repeated updates, immediate answers, concurrent
entry, rollback, expired and removed features, post-finish cursors, weekly ID
randomization and migration of a formatted unpublished FAQ preview.

Runtime `d77e00c` passed its exact-head CI/Sonar and was deployed to the dedicated
test bot on the dedicated private test host. Real Desktop input established its actual Update
ID, survived a service restart and populated the same unpublished preview.
Cancel returned to the original management card, removed shared input and
cancelled the domain draft. Published FAQ text/revision and the test panel
process remained unchanged. This is Desktop/restart evidence, not a mobile or
support workflow acceptance claim.

<a id="topic-4"></a>

## Support adoption

The support form adapter uses the same coordinator for topic, message and
cancellation transitions; see [support-input.md](support-input.md). Saving one
explicit reply finishes input with its posting and presentation intents in the
same commit. Invalid input rolls back attempted domain writes before retaining
the prompt. Polling handlers were still pending at this step. See [the integrated workflow](support.md) for subsequent work. Bound late album parts use
their durable original-message binding before generic input routing and must
not consume or cancel a newer feature's context.
