# Administrative user directory

[English](user-directory.md) | [Русский](user-directory.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

The directory reuses the bot's customer registry and shared administrative
profile. It adds no user registry, panel method, schema migration or panel
write. Native client ownership remains the existing commercial desc convention;
manually created matching access is not a separate category.

## List and access observations

The administrative entry opens Active by default. All shows the users known to
the bot, including administrators and unreachable users. A positive native
subscription owner does not create a customer identity for this directory.
Ten-row pages sort by last bot interaction descending, then TGID ascending.
Rows contain the current username and TGID, or just TGID when no username exists.

Active is the intersection of known identities with the union of current paid
and new-system trial access. Paid eligibility uses native enable and expiry,
including unexpired, unlimited and native delayed-start terms. Traffic volume
does not independently end this administrative paid status. The new-trial
reader must apply the actual new trial lifecycle's semantics rather than
copying the paid rule or importing old trial eligibility/accesses.

Active reads current new trials and recognized paid clients. A missing
required source makes Active unavailable. All and exact search remain usable
without the panel or trial service. F22 still requires dedicated-bot acceptance
with genuine new trials.

## Search and return context

Search accepts a positive TGID or an exact username, with or without `@` and
without case sensitivity. It searches all known identities regardless of the
original list's access filter; the prompt states this explicitly. An unknown
TGID is an empty result, not a newly created customer. Ambiguous names list all
matching TGIDs with a warning to verify the identity. No first match is assumed.
Renamed and removed usernames use the same current customer registry.

The inline search prompt reuses the input coordinator and administrator guard.
Its source mode/page survives cancellation and restart. Search results retain
the query across pages and shared-profile entry/return. Editing a card cannot
reassign the selected numeric profile target. Authorization applies to entry,
input, paging, profile navigation and restore; superseded callbacks stay inert.

Each page stores one opaque previous-page view reference and the current keyset
position. This permits previous, next and first controls without a growing
cursor array or a pagination table. Profile Back restores the exact source
mode, query and page. Existing support/profile/ticket return behavior remains
on its existing path; there is one profile implementation.

## Validation and remaining work

Nine selection cases, 28 directly affected native/access read cases and 35
composed/navigation/shared-profile cases passed locally. Coverage includes
empty/large selections, real empty search versus unavailable access, full
pagination, exact and ambiguous usernames, fixed profile IDs, cancellation,
restart, revoked authorization, stale controls and presentation failure recovery.
No full suite was rerun locally. Latest-head Actions/Sonar and actual dedicated
Telegram acceptance remain required. Complete Active additionally requires the
new trial source; the runtime contains no synthetic substitute for it.
