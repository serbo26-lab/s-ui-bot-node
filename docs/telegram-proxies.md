# Telegram proxy catalog

[English](telegram-proxies.md) | [Русский](telegram-proxies.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

The agreed function manages existing URL metadata, not proxy servers. It has a
global switch and default paid/paid-or-trial audience. Entries preserve stable
numeric IDs and order and have a title, URL, enabled flag and explicit mode:
inherit, public, paid or paid-or-trial. An explicit mode overrides the default;
neither public access nor paid rights override a disabled section or entry.

Private access requires an unexpired or unlimited recognized commercial
subscription or a genuine new trial. Enable and traffic counters do not determine
this entitlement. Old native TEST records/history are excluded. This differs
from broadcast active-access selection and must not reuse that predicate.
Unreliable observations cannot disclose private links; public entries remain
available when the section is enabled. Closing the section cannot revoke URLs
already copied by a recipient.

No native API extension is needed for URL metadata; customer ownership/expiry
uses the existing subscription read contract. The panel retains infrastructure
responsibility. There is no SSH, installer, backend selection or connection probe.
The native route inventory contains no Telegram-proxy metadata catalog to wrap.

The catalog implements visibility, validated values and
current native rights. The rights source reuses native validation, commercial
marker recognition and exact genuine-grant correlation; it rechecks the marker
and grant bases after one native client observation. A missing source fails
explicitly and cannot produce reliable false rights. Button-label validation is
shared with the existing information-link editor rather than duplicated.

The catalog repository provides revisioned configuration and
add/edit/remove/move operations. Numeric IDs are stable and never reused;
duplicate titles and URLs remain valid. Explicit ordering handles equal legacy
sort values without changing identities. Competing stale revisions fail rather
than overwriting another administrator. These URL-only operations call no remote
service. The global enabled value is the existing `Feature.PROXY` flag, shared
with the main-menu editor. A change through either screen invalidates the other
screen's pending review; there is no second visibility switch. Bot migration 47
adds catalog settings, ordered entries and input receipts only. Applied bot
migrations 1–46 remain unchanged. No native schema changes are involved.

The customer read service rechecks the catalog after native observations. A
concurrent global switch or entry change invalidates the response. Public-only
catalogs avoid native reads; an unavailable private-right source retains public
entries with an explicit unreliable-rights status and reveals no private URLs.

Confirmed commands now reuse `InputCoordinator` and `FormSessions`. Add/title/URL
input, individual switches, visibility, ordering, deletion and global settings
retain the original catalog revision until explicit save. The catalog mutation
and saved receipt commit together. Restarted or concurrent saves replay that
receipt; stale catalog revisions, expired forms, foreign actors and revoked
administrators cannot publish. Replacing or cancelling an input never publishes.
The form schema belongs to that same additive bot migration.

The last administrator-menu entry opens this catalog. Each mutation shows its
exact staged value before confirmation; additions open the saved entry, deletion
returns to the original page, and cancellation restores its source. A removed
entry cannot trap an administrator in a cancelled form. Both lists paginate in
eight rows. Customer entry, historical prototype callbacks, refresh and page
changes use the same current rights/visibility projection. A disabled section
replaces old controls with an unavailable card. Native description formatting
and intentionally empty SQL content are preserved. The description is editable
through the existing text editor, not another form system.

URL and label validation are shared with information links. A complete URL must
fit 2,048 UTF-16 units so native preview and detail cards never silently truncate
credentials or fail after capture. Destination validation performs no HTTP, DNS
or proxy connection request. Adding or removing a catalog entry cannot alter
panel clients, subscriptions, nodes, proxy services or copied URLs.

Revision `f417eba` passed both required checks, 3,098 full Linux CI cases at 94%
coverage and strict Sonar with zero unresolved issues. One isolated bot 46-to-47
activation preserved all 76 previous bot tables/data, the previous profile and
native clients/schema/service. Applied bot migrations 1–47 are immutable.

One combined actual Telegram/stand pass verified the last admin entry, invalid
URL rejection, confirmed creation, explicit public mode, stable-ID rename,
ordering, retained draft/buttons over a real restart, paid/public customer
links, shared catalog/menu switch round trip, withdrawn old-card refresh, both
pagination paths, deletion preview/cancel and source/page return. A bounded
unavailable-native-read fixture hid private URLs while retaining public entries
and an honest warning; exact configuration restoration recovered the normal
projection. Synthetic fixtures were removed through the product repository,
original switch/audience restored, and actual Telegram showed the empty state.

F29 remains Connected: genuine-new-trial rights and final confirmed deletion
through Telegram are not yet live-accepted. Source-preserving legacy catalog
import is part of F32; no old database is imported implicitly during migration
or startup. Production is unchanged.
