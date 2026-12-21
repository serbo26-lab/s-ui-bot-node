# Support list and history presentation

[English](support-presentation.md) | [Русский](support-presentation.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Directory and identity](#topic-1)
1. [One coherent history snapshot](#topic-2)
1. [Native media and complete fallback](#topic-3)
1. [Answers on other pages](#topic-4)
<!-- /contents -->

The presentation builders use `SupportRepository` and SQL copy. They perform
no Telegram I/O and do not claim a display simply because a history page was
constructed. The polling controller and durable presentation worker consume
these builders; see [support-publication.md](support-publication.md) for the
integration and its remaining acceptance limits.

<a id="topic-1"></a>

## Directory and identity

Customer entry shows one clear action to start a conversation or open the
active one. A separate history action keeps access to older tickets, filters
and search. New public history headers, list rows and notices use customer
templates. Operator IDs and profile links are never injected into the
customer's headers, including the ordinary-message fallback. The body of a
message retains its original Telegram entities as authored. Successful
submission confirms storage and does not claim delivery to another person.


Directory state retains the selected status filter, literal search query and
the complete status/activity/ID cursor. Ten ticket rows are rendered per page;
there is no fifty-ticket cutoff. Button actions contain stable ticket IDs only
inside opaque persisted navigation state. Current customer usernames follow
the same lookup semantics as the directory: an explicitly removed username
does not fall back to an old snapshot.

Operator rows contain the ticket number, status, current identity, compact subject,
actor-specific unseen count and public activity time. Subject compaction affects
only the list preview. Full stored text and the full history subject remain
available; presentation never rewrites the ticket. Filter and refresh controls
use the common Screen model and SQL labels.

Operator history headers use the common Telegram `user_reference` helper for clickable
numeric IDs. The shared content renderer now accepts formatted variables,
retaining both SQL template entities and inserted link metadata at every
occurrence. It does not interpret inserted text as another template.

<a id="topic-2"></a>

## One coherent history snapshot

The latest page is page 1. Within each page entries run from oldest to
newest. The page number follows the browsing session. The cursor is the
first visible message ID on the previous page, so new arrivals do not shift
older pages. A page contains up to 12 complete messages. Large text or media
can reduce that number, so the title never predicts a total from row count.
The latest action clears the cursor and rereads the conversation. The
one-page return uses the stored navigation parent. Refresh and presentation
changes keep the current position. Both customer and staff views follow the
same rules with the existing visibility predicates.

`snapshot` reads the owner-checked ticket, current username and visible history
inside one SQLite read transaction. Notes are excluded before customer paging.
Pages open at the latest twelve visible records, then preserve chronological
order within the page. A size budget can reduce the page by whole older
messages only; the precise oldest included ID leads to the remaining history.
A single long message is never truncated to meet that budget.

Dates are rendered with the selected IANA timezone, defaulting to Europe/Moscow,
and the SQL date format. The pinned `tzdata` distribution provides the fallback
database on systems without operating-system zone data. UTC storage is unchanged.
Each record retains its sender role/ID and timestamp. Internal notes are visibly
labelled for administrators. Known automatic-closure keys resolve through SQL
copy without modifying their original stored value.

<a id="topic-3"></a>

## Native media and complete fallback

`HistoryScreen.native` combines the summary, message headings and real media
blocks. Captions, native entity metadata and repeated album captions remain
intact. An unsupported entity requests ordinary Telegram fallback for the
complete page rather than becoming plain text or a file placeholder.

`ordinary` returns a complete ordered method plan using existing Telegram file
references. It preserves formatted text, captions and entity-safe continuations;
it downloads no file. An unavailable historical attachment is reported explicitly
alongside its retained text. That record is excluded from successful public
display candidates, and its original file reference remains unchanged.

`displayed` contains only the exact accessible public message/revision snapshots
in the page. The application must record them after successful complete delivery.
Notes cannot enter public display receipts. Native mapping or ordinary plan
construction alone never marks history viewed or authorizes source deletion.

Tests cover SQL edits, owner isolation, current/removed usernames, filter/query
and cursor retention, chronological paging, whole-message size adaptation,
notes, all five media types, repeated album captions, unsupported-entity fallback,
long historical captions, inaccessible media, system events and timezone output.
The dispatcher runs a synthetic journey in tests/test_support_journey.py.
Independent Telegram accounts are still needed for live acceptance.

<a id="topic-4"></a>

## Answers on other pages

A historical page offers the latest messages only if newer entries are actually
visible in the current role. This includes the anchored page retained after a
reply. The customer sees an invitation to read those messages instead of a
current answer status beside an older question. An unavailable latest attachment
is reported and excluded from display receipts. When the parent is the
directory, only one return button is offered. A distinct history parent remains
available alongside a direct jump to the directory. Dismissing a view does not
close the ticket. Closing and reopening still require confirmation.

Exercise one public reply, a private note, a page cursor, both presentation
modes and a fresh dispatcher. Verify that only the public reply changes the
customer's latest-message action. Check the directory filter after returning.
