# External source catalog

This agreed function assigns existing external connection keys or one native
External Subscription URL to selected commercial tariffs and genuine new trials.
It does not create VPN providers, remote users, nodes or server files. A text/TXT
source may contain individual keys or a feed URL. Native External Subscription
delivery stores one URL; the panel fetches it when producing subscriptions.

The functional block is not connected yet. Internal components cover bounded
input/downloads, shared text/TXT preparation, revisioned catalog persistence,
last-good checks, existing native conversion and pure link projection.
Its schema is not registered or applied; no synchronization
worker, panel write or deployment is included.
F30 is Code implemented. Root activation and native application remain incomplete;
this is not a Connected or Verified function.

## Input boundary

UTF-8/BOM text or standard/URL-safe unpadded Base64 accepts 1–1,000 key lines within
256 KiB. Blank lines and comments are skipped. The line limit applies before
deduplication; one invalid key rejects the complete input. First occurrence order
is retained. Supported keys are VLESS, VMess, Trojan, Shadowsocks, Hysteria2/HY2,
TUIC and HTTP/HTTPS/SOCKS5 proxies. Endpoints require an explicit valid port and
the corresponding structural identity; this does not prove connectivity or every
protocol-specific option. Only source-owned VMess/Shadowsocks Base64 is normalized
for native parsing. Manual native links are never reparsed or normalized.

Proxy HTTP(S) URIs require no path, even a trailing slash. Credentials, query and
encoded display label remain intact. In External Link input, a pathless HTTP(S)
endpoint with an explicit port is a proxy, not a feed to download. Credentials,
fragments and multiline values are never automatically treated as feed URLs.
Native-sub delivery selects its single feed URL explicitly.

Feeds allow public HTTPS and the existing explicit exception
`http://127.0.0.1:18080/example.txt`: numeric loopback, explicit port and non-root
path. Localhost names, alternate private HTTP destinations, userinfo, fragments,
whitespace/control characters and overlong URLs are rejected. Parsing makes no
network request. The downloader rejects the entire DNS answer if any address is
nonpublic and returns those validated answers directly to the connector. It uses
verified TLS, rejects redirects, ignores environment proxies and has an 18-second
deadline. Wire and decoded bodies are independently bounded to 256 KiB. Gzip and
both wrapped/headerless DEFLATE require complete bounded decompression; malformed,
truncated and unsupported encoding responses fail. No individual connection key
is fetched. A source URL or credentials are never included in public exceptions.
Cancellation propagates instead of being recorded as a source failure.

This policy describes bot downloads, not the panel's later native fetching. The
existing native `subConvert` operation already exposes External Subscription
parsing. Current native source uses verified TLS, a ten-second timeout and an
eight-MiB body bound, but follows redirects and allows local destinations. A bot
precheck cannot guarantee subsequent native DNS/redirect behavior. Loopback refers
to the host doing the fetch: the bot for expanded External Links, the panel for
native subscriptions. Separate-host deployments must not treat a successful bot
loopback check as proof that the panel can read that file. A bounded read-only
stand probe verified existing `POST subConvert`: the panel read an ephemeral
loopback feed and returned its synthetic outbound without changing a client or
the native service/binary. The temporary server was closed. This capability probe
is not full user acceptance or authorization for client writes.

## Catalog persistence component

New sources are enabled and unassigned. Stable numeric IDs are never reused;
duplicate names are valid. A tombstone removes source material and assignments
from active storage while retaining identity and timestamps. It is not secure
erasure of SQLite pages, WAL or backups. Text/URL origin and External Link/native
subscription delivery remain separate validated fields; a native subscription
holds exactly its one source URL, never an expanded key list.

Metadata, switches, assignment changes and deletion use one catalog revision
inside `BEGIN IMMEDIATE`. Concurrent or stale commands cannot overwrite each
other. Up to 64 undeleted sources are retained. For each tariff or trial audience,
enabled assignments are deduplicated by native type plus URI and checked against
2,000 entries and the previous approximately one-MiB UTF-8 budget. A rejected
assignment leaves the entire catalog unchanged. Disabled sources do not consume
an audience's delivery budget. No native client or remote request participates
in these transactions.

Stored definitions are validated on read; corrupt source material is unavailable,
not a successful empty source. Metadata-only changes preserve the last check;
replacing input invalidates that check. Syntax validation does not fabricate a
successful network check.

Checks download and validate the complete input outside SQL transactions. A
short source-revision compare-and-set then commits the result. Errors and
assignment-capacity rejection record a failed check while preserving the previous
valid links and assignment. An edit, deletion or a newer completed check fences
out an older response; a deleted source cannot be resurrected. A changed link set
advances the catalog revision, invalidating stale assignment previews. Unchanged
success/failure only updates the source check revision and observation, avoiding
needless invalidation of metadata previews. Native-sub checks use this existing
panel converter, discard outbound credentials and retain their exact single URL.
They do not download on the bot host or replace the URL with returned keys. An
unavailable converter fails closed; no bot-side loopback fallback is used. Text checks are
syntactic and never claim a real VPN connection test.

Pure projection selects enabled sources for one known commercial audience or the
genuine new-trial audience. The caller must establish current managed access
first. Deduplication uses native type plus URI and stable source order. Only an
`external` or `sub` row with an exact positive `bot_external_source:<id>` remark
is owned. Merge preserves all other maps, their extra fields, order and manual
duplicates without reparsing their URI. An identical manual row is never claimed;
removing a source therefore leaves that row intact. Malformed native maps fail
closed. Projection has no native read, write or financial side effect.

Text and TXT document bytes share one preparation path: literal keys never start
a fetch, URL expansion produces External Links, and native-sub delivery invokes
the native converter. Prepared creation/input replacement commits the successful
check and source content in one bot transaction after validation, preserving the
source ID, enabled state and assignments on replacement. Stale confirmation fails
without changing the previous catalog.

The confirmed editor now shares input ownership, ordering, cancellation and saved
receipts. Delivery selection, name/input replacement, switches, removal and
tariff/trial checkboxes remain drafts until confirmation. Download preparation
runs outside SQL; a newer form fences a delayed response. Source list/detail and
form cards use SQL copy with opaque bounded callbacks and assignment pagination.
The impact estimate uses enabled, unexpired managed commercial access and exact
genuine new-trial identities; Double VPN counters alone do not remove paid access.
Unavailable native observations hide confirmation instead of claiming zero.
The count is candidate subscriptions under the old/new assignment, not people or
proof of native application. Capacity is checked before displaying confirmation.

Telegram controllers now compose these cards and forms with the sales-parent
restoration callback. Bounded TXT transport checks metadata and actual in-memory
bytes under one deadline; it never creates a server file. A declared long
navigation action acknowledges its Telegram callback before network work.
Existing destinations keep their previous acknowledgment policy. The manual
source check refreshes the same card after its result. Restarting during a
read-only check leaves a refreshable card, not an authorized access mutation.

The refresh operation checks at most four enabled expanded URL sources
sequentially, oldest first, using a persisted fifteen-minute due boundary.
Literal text and native External Subscription URLs are excluded. Failures retain
the previous keys and postpone another scheduled check; cancellation is not a
failed-source observation. A changed source revision is skipped before fetching.

The runtime includes the Sales entry, migration 51 and a bounded refresh job.
A source check updates the bot cache only. The administrator must not infer
delivery to a subscription from a successful check. Use the staged inspection
described in migration.md to measure differences on an isolated panel.
Real Telegram navigation and scheduled feeds require separate acceptance.

## Existing native API and preservation limit

The existing full client-detail read exposes native links. The normal client
edit is already available through `POST save`; an extra API is not justified
merely to reproduce that full-card operation. Native External Link/Subscription
types are `external` and `sub`. Existing normal link generation preserves provided
non-local string maps.

Normal editing is not a partial links patch. It receives a complete client,
regenerates local links and interprets submitted zero upload/download counters as
a reset. A bot GET followed by a full-card POST therefore cannot guarantee that
traffic or concurrently added manual links are preserved. Bot serialization does
not lock panel operators or its traffic job. There is no native per-client CAS
being assumed. No sentinel counters, new reset behavior, panel business registry
or hidden guarantee exception has been introduced. The required narrow-write API
disposition remains pending before any automatic client mutation is connected.

All catalog, assignment, last-valid-cache and attempt/recovery state belongs in
bot SQL. Source ownership must remain explicit through stable imported IDs and
native source markers, preserving manual and unrelated links. Existing API
capabilities are reused first; any demonstrated exposure gap requires a separate
minimal panel PR, with no autonomous merge or deployment. Staging imports reviewed source IDs, definitions and check metadata.

On backend 1104c5929694 the disposable test submitted a different marked link
through editbulk. The detail read returned the unchanged manual row. See
service/client.go (editbulk and findInboundsChanges with fillOmitted), which
restores the original Links and Config. Ordinary edit takes a full credential
configuration. Neither operation exposes an atomic compare of identity and old
links. A conditional patch preserving counters and concurrent manual rows would
need a new panel behavior, outside this bot change. No automatic write or
removal is enabled. Recheck both a coincident manual URI and independent
concurrent edits before any future activation.

## Destination policy in the service

Native validation sends an address to a resolver running on a different host.
Only exact, privately reviewed addresses in source_trust.native_feeds are
eligible, including the query string. The service denies all such calls by
default. A changed path, port or query requires a new review. Approve only a
controlled endpoint whose resolution, redirects and response size are trusted
from the panel host. The allowlist cannot constrain a remote redirection after
the panel has accepted a URL.

The bot downloader accepts public HTTPS with the bounded local transport.
Its numeric loopback HTTP exception additionally requires an exact entry in
source_trust.local_downloads. Local download approval does not grant panel
access and vice versa. The same policy runs for add, replacement, manual check
and scheduled expansion. Keep both lists private and empty unless needed.
An invalid destination leaves the prior published data in place.
