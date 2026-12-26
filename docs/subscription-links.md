# Subscription links

[English](subscription-links.md) | [Русский](subscription-links.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Authorization and consistency](#topic-1)
1. [Telegram behavior](#topic-2)
1. [Other card facts](#topic-3)
<!-- /contents -->

The native panel already exposes `GetFinalSubURI` in the `subURI` field returned
by `GET apiv2/load`. Use that published value, its exact native client Name and
the existing subscription route. Do not infer the domain from the API host or
copy subscription host settings into a parallel bot configuration. No new endpoint is needed for the existing formats.

HAPP (`format=happ`) and Clash Mi (`format=clash`) are enabled by default.
The administrator can independently hide each format (including its copy and
import controls). Sing-box / JSON (`format=json`), plain and
Shadowrocket start disabled. Only supported panel formats can be displayed.
Shadowrocket uses the exact addresses returned by `GET apiv2/shadowrocket/links?id=…`:
server YAML, optional signed rules and optional installation page. Never construct the
rules URL. The full load reports `subDeliveryFormats` and `subImportFormats` independently.
If the link endpoint is unsupported, invalid or unavailable, hide Shadowrocket controls
without affecting the existing formats. The panel
continues rendering all protocols, credentials, subscription bodies and client
compatibility. The bot does not fetch or parse the subscription body. The
published base must be an absolute HTTP/HTTPS URI ending in a slash, without
credentials, query or fragment. Encode the exact Name as one path segment; do
not rename the client or guess a replacement for an unaddressable native route.

<a id="topic-1"></a>

## Authorization and consistency

The owner-scoped reader lists current native clients, reads the published URL
context only for an owned listed target, then re-reads the exact full client.
The existing final TGID/PLAN and catalog checks apply after the URL read. The basic paid path uses three bounded native GETs for list, URL and detail. IP observation and trial checks can add requests. When Shadowrocket is both selected and advertised,
one additional read obtains the selected client’s links before the final ownership
check. Discard those links on identity changes. The bot does not persist or cache customer URLs. Unrelated native load fields, including configuration and TLS,
are discarded after the bounded response is projected.

A missing/invalid URL context leaves access facts readable, with an explicit
unavailable-link notice. No fabricated root, old copy button or guessed URL is
used. A missing client, changed owner, contradictory markers or failed current
client read makes the card unavailable, preserving the existing refresh flow.
These observations are not a cross-request atomic snapshot or native revision.

<a id="topic-2"></a>

## Telegram behavior

Each format has independent Show/Hide and Copy controls. URLs are hidden in the
message body initially. Native `CopyTextButton` copies without disclosing text
in the message or sending a new message. Reveal injects the complete URL as a
code entity using the existing SQL rich-text renderer. Repeated actions edit the
same message. Moving to another subscription hides both formats; refresh and
restart retain the selected native ID and reveal state and reauthorize it.

Copy text is limited to 256 UTF-16 units. Longer URLs receive no unsupported
copy control and are never truncated. SQL copy explains how to reveal and copy
the complete text. The existing formatted text pagination preserves arbitrarily
long card content. All visible labels and explanations are SQL resources;
initial seeding fills missing keys. [Stock upgrades](stock-upgrade.md) preserve customized text.

URL values are excluded from object representations, callback payloads and
navigation SQL. Callback state stores only native ID, text-page position and two
boolean reveal flags. Native copy necessarily embeds its value in the private
message's Telegram button markup. Hidden display is not encryption: the bot
cannot reauthorize a client-side copy click or revoke an already delivered URL.
Current ownership is verified before every new display/update. Do not claim
that changing TGID erases previously received credentials or messages.

<a id="topic-3"></a>

## Other card facts

A finite cyclic quota displays the native reset interval and next-reset date.
Unlimited quota or disabled automatic reset displays neither row. Missing or
unrepresentable dates/intervals remain unknown; no reset schedule is invented.
This changes presentation only, not panel traffic, counters or reset behavior.

Candidate tests exercise native root validation, exact encoding, read races,
independent controls, native copy boundaries, unavailable context, long links,
foreign actors and restart. Actual Telegram and native endpoint acceptance is
recorded separately after deployment. IP facts and commercial actions remain
separate functions and are not enabled by these controls.
