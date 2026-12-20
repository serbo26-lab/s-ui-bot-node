# Support message and attachment data

[English](support-media.md) | [Русский](support-media.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

`telegram.incoming` extracts original text/caption and native entities without
trimming whitespace or converting through Markdown. FAQ editing uses the same
text extractor. Support extraction accepts text, photo, document, video, audio
and voice. The largest photo is selected by dimensions rather than array order.
File references, names and MIME types are retained; no media is downloaded.
An album element retains its Telegram media-group identifier for the later
durable collector. Extraction is not authorization: handlers still check the
private actor, current role and selected input context.

`content.media.Attachment` is the shared reference value for rendering and
delivery. It contains kind, file ID, original formatted caption and optional
metadata. URLs, local paths and control characters are not file IDs. These
values are excluded from representations. Unsupported content is rejected
explicitly instead of being recategorized as an unrelated media type.

## Historical albums

A targeted check of the approved legacy reference inspected
`support_extract_message_payload`, `support_media_group_items_from_payload`
and `support_build_media_group_payload`. The stored legacy kind is
`media_group`; its `file_id` is JSON with an `items` array of `type`/`file_id`
objects. The former reader also accepts a bare array. The new decoder supports
both shapes and the new `album` kind. It does not rewrite historical rows or
reorder their files.

Legacy albums retain only a combined caption. That existing caption appears
once, with the first file; missing per-file captions are not reconstructed or
invented. Unknown, incomplete or malformed items reject the whole album rather
than silently dropping part of the history. An unavailable attachment must be
reported by the presentation layer while retaining the original stored record.

## New albums

Version 2 stores each element's caption text, native entities, filename and
MIME type alongside its Telegram reference. Explicitly empty captions differ
from missing legacy captions. Original order, repeated identical captions and
UTF-16 entity metadata are retained. The combined message text is a lossless
caption projection for existing history/search presentation; subjects remain
the only text searched by the ticket directory.

Telegram's two-to-ten element album limits and homogeneous document/audio
group rules are validated without truncation. Photos and videos can be mixed.
Voice is a separate message. This does not introduce customer quotas or new
ticket cooldowns. Captions are not reduced to placeholders or stored file bytes.

## Verification and integration

Thirty-five focused cases cover every supported input kind, original native
metadata, largest-photo selection, new album round trips, legacy object/array
formats, ordering, repeated captions, invalid references and whole-album
rejection. The assembled FAQ input regression remains passing with the shared
extractor. All committed values are invented fixtures.

This component supplies extraction and the stored-media codec. The durable
cross-update album collector, support forms, real history rendering and delivery
worker are separate integration steps. It does not by itself complete support
or import production history.
