# External source catalog

This agreed function assigns existing external connection keys or one native
External Subscription URL to selected commercial tariffs and genuine new trials.
It does not create VPN providers, remote users, nodes or server files. A text/TXT
source may contain individual keys or a feed URL. Native External Subscription
delivery stores one URL; the panel fetches it when producing subscriptions.

The functional block is not connected yet. Current implementation covers bounded
input only; no migration, synchronization worker, panel write or deployment is
included. F30 remains Not started until its actual catalog/application exists.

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
network request. A future fetcher must validate every resolved address, pin that
resolution for the request, verify TLS, reject redirects, ignore environment
proxies and stream within the byte/deadline limits. Syntactic URL acceptance is
not a completed SSRF-safe fetch implementation or a claim about native fetching.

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
minimal panel PR, with no autonomous merge or deployment. Legacy source catalog
import and stable-ID/history preservation remain part of F32.
