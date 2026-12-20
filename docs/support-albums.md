# Incremental support albums

[English](support-albums.md) | [Русский](support-albums.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Telegram supplies a media-group ID with each element, without a count or end
marker. Intake does not infer completion from a debounce timer. Migration 9
stores each source element independently and binds a private-chat media group
to one logical support message.

`SupportAlbums.begin` accepts the first part for an explicit new-ticket or
reply destination. Ticket gates, first message, source receipt, group binding,
original part and counterpart notification intent commit together. A single
known part is a valid partial snapshot, without claiming that the album ended.
Existing creation/reply/cooldown rules still apply. Notes do not accept albums.

`append` handles only an already-bound group, independently of any later input
form. Current ownership and administrative role are checked again. An unknown
group returns no result; it is not captured as a new reply. Source message IDs
are unique within the actor's private chat. Identical repeats replay; changed
content or reuse across groups/messages conflicts without overwriting history.

Original text/entities, file references and metadata are append-only. The
logical projection orders parts by source message ID, retains repeated captions
and increments its content revision. No file is downloaded. The native ten-part
and media-kind constraints reject an extra incompatible element without losing
accepted parts. Unsupported live photos are rejected explicitly rather than
silently reduced to their compatibility still image.

Late parts survive process restart and enrich the original message even after
explicit ticket closure. They never reopen a ticket, change its waiting party,
move public activity time, extend the auto-close deadline or add another public
notification. Ticket revision increases, invalidating stale lifecycle buttons.
A coalesced history-refresh intent records the latest content revision. Its
future worker must not replace a newer reply notification with an older album.

History includes the content revision. After successful presentation, callers
record exactly those `(message_id, content_revision)` snapshots. Recording an
older snapshot cannot clear a newly arrived file. Counters compare each actor's
displayed revision with the current one. Existing schema-8 receipts remain valid
at revision one; migration does not fabricate later views.

`source_ids` returns only the sender's accepted Telegram message IDs within a
specific rendered revision. It does not delete anything or prove successful
display. The application must first commit intake, successfully present the
history and persist the display result before deleting original user input.
Unknown send outcomes retain the originals. No timer discards pending groups.

SQLite verification covers concurrent intake/replay, restart, out-of-order and
late files, changed-source conflicts, role revocation, new FAQ input isolation,
closed tickets, notification/deadline preservation, transaction rollback,
versioned display races and schema-8 upgrade. All fixtures are invented. The
polling collector, support forms and delivery worker remain separate wiring.
