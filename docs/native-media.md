# Native text and media rendering

[English](native-media.md) | [Русский](native-media.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Attachment rendering](#topic-1)
1. [Acceptance boundary](#topic-2)
1. [Editable history capability probe](#topic-3)
<!-- /contents -->

`telegram.native_text` translates the platform-neutral text/entity model into
Bot API Rich Text nodes and Rich Message blocks. Inline boundaries use UTF-16;
overlapping styles are segmented without losing either range. Link segments
retain the original complete destination. Custom emoji remain indivisible
leaves, with surrounding styles preserved independently of source entity order.

Supported mappings include the standard inline styles, explicit/automatic
URLs, email/phone entities, user mentions, date/time metadata, custom emoji,
code blocks with language and ordinary/expandable quotations. Block structure
can include code inside quotations. The shared formatted-text fragment helper
preserves attributes and rejects surrogate or custom-emoji splits.

Unknown entity kinds, extra metadata on known kinds, malformed attributes,
crossing block ranges or excessive nesting return an explicit unsupported
result. Callers must use the original ordinary Telegram text/entities in that
case. The mapper must never quietly discard a future field or guess an
equivalent visual format. Existing FAQ document delivery is unchanged by this
component; its text extraction already shares the new incoming-message helper.

<a id="topic-1"></a>

## Attachment rendering

`telegram.media.rich_attachment` creates actual photo, document, video, audio
or voice-note blocks from the existing Telegram reference. Formatted captions
use Rich Text. Captions requiring block structure are placed immediately after
the media block, retaining code languages and quotations. An unsupported
caption requests full ordinary-media fallback rather than silently becoming
plain text or a file placeholder.

`attachment_methods` returns an ordinary Bot API delivery plan without making
network calls. It keeps the initial caption within 1,024 UTF-16 units and moves
the complete remaining historical text into entity-preserving continuations of
at most 4,096 units. Files are not downloaded or re-uploaded. Usernames, file
references and credentials are not inserted into callback data by this layer.

The application executes and persists each known method result separately.
An unknown send outcome is not proof of failure or success. This helper does
not own retries, notification replacement, display receipts or source-message
deletion. Those operations belong to the durable support delivery workflow.
Delete original user input only after durable intake and successful accessible
presentation, never merely because a delivery plan was constructed.

<a id="topic-2"></a>

## Acceptance boundary

Twenty-six focused cases cover native node metadata, overlapping styles,
quotes/code, future-field fallback, all five media kinds, long caption plans
and UTF-16/custom-emoji boundaries. The combined local input/renderer suite
passed 493 tests at 97.63% coverage before the additional future-field case;
that new case also passes. Runtime head `1c4ad15` passed both required checks,
an OK Sonar quality gate and zero unresolved findings before deployment to the
dedicated test bot. Real Bot API responses verified all five media kinds,
formatted captions, complete long-caption continuations and native quote/code
blocks. Telegram Desktop displayed the combined rich message with actual
attachments; its photograph opened in the media viewer. Audio and voice controls
were present, but playback and mobile clients were not tested. All fourteen
synthetic rehearsal messages were removed through their recorded API receipts.
Operational identifiers and file references remain outside the repository.

All repository fixtures are invented. The support screen, durable cross-update
album intake and notification worker are not completed by these helpers.

<a id="topic-3"></a>

## Editable history capability probe

A later private probe on the same runtime `1c4ad15` accepted complete native
paragraphs of 8,192 and 32,768 characters and a 6,000-character media caption.
Adding a photo and then removing it through `editMessageText.rich_message`
retained the same message ID. Both synthetic messages were deleted through
their recorded receipts. File references and recipient details remain private.

These are verified test cases, not a claim about a universal maximum or mobile
rendering. The [Bot API rich-message definition](https://core.telegram.org/bots/api#inputrichmessage)
describes the block format without an aggregate character limit. A history
composer still needs bounded pages and complete fallback for content it cannot
represent; no part may be silently dropped to fit a card.
