# Native panel reads and subscription markers

[English](native-panel-reads.md) | [Русский](native-panel-reads.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Transport and native wire](#topic-1)
1. [Marker policy](#topic-2)
1. [Verification and remaining work](#topic-3)
1. [Native group observations](#topic-4)
<!-- /contents -->

The native client can retain all four connections between requests. The maximum concurrency remains four per transport. A custom HTTPX transport owns its own pool and must set limits explicitly for comparable measurements. Measure entire actions and individual reads separately.

The runtime uses the native adapter. See [the audit](final-audit.md) for
the pinned API and [the reassessment](panel-api-reassessment.md) for the
rejected storage proposal. No panel schema or deployment change is included.

<a id="topic-1"></a>

## Transport and native wire

`integrations.panel.native` reads the existing API with a file-backed native
token and a configured HTTPS root ending in `/apiv2/`. It does not need a panel
identity table, generated integration token, capabilities endpoint, group
enrollment or per-client registration.

The native adapter uses a bounded HTTPS transport shared with the historical proposal.
Redirects and environment proxy inheritance are disabled; TLS verification
uses the HTTP client's default trust. Connections and timeouts are bounded.
The native response budget is four MiB because the existing client directory
is not paginated. Larger responses fail explicitly; there is no truncation or
partial directory result. Request errors are redacted and reads are not retried
implicitly. Cancellation propagates and client ownership includes explicit close.

The following native reads serve recognition and catalog selection. The same adapter also implements [link discovery](subscription-links.md), IP observations and [client writes](panel-contract.md).

| Method | Existing route | Result |
| --- | --- | --- |
| `clients()` | `GET /clients` | Immutable reduced native client projections |
| `client(id)` | `GET /clients?id=…` | One exact full-card projection |
| `client_for_save(id)` | `GET /clientForSave?id=…` | Current card and opaque revision for protected writes |
| `client_ip(id)` | `GET /antiabuse/clients?ids=…` | Individual IP observation and last confirmed excess when available |
| `linked_client(id)` | `GET /clients?id=…` | Link-aware projection for source reconciliation |
| `subscription_context()` | `GET /load` | Published base URI, optional `subDeliveryFormats` and `subImportFormats` |
| `shadowrocket_links(id, name)` | `GET /shadowrocket/links?id=…` | Available server-issued links for that client, including signed rules |
| `group_names()` | `GET /antiabuse/groups` | Exact existing group names |
| `group_facts(name)` | Existing group names, `GET /nodes`, `GET /antiabuse/settings` | Current configured node membership and displayed native group/default IP policy |

HTTP 200 is not success by itself. The decoder requires the native
`success/msg/obj` envelope. False success, missing facts, duplicate JSON members,
non-finite numbers, invalid UTF-8/JSON and inexact field types fail explicitly.
Duplicate client IDs, another returned ID or several cards for an exact detail
request are integrity errors. Explicit empty lists are valid; failed reads are
not empty lists. Native errors never expose their message body.

Reduced lists and full cards have different models. Required full-card totals
and reset fields cannot be inferred from a reduced result. Current counters,
lifetime counters and reset policy remain separate facts. The read models for display discard config, credentials, raw links and unrelated native fields. Separate link-aware projections serve reconciliation. Exact Name and group spelling remain
unchanged. This is a backend adapter; a caller must apply customer authorization
before displaying client data.

<a id="topic-2"></a>

## Marker policy

`subscriptions.markers.paid_markers` recognizes existing paid-access metadata
without checking its creation origin or payment history. The caller supplies
the exact accepted PLAN spellings mapped to configured commercial offer keys,
including historical aliases. Deployment tariff names and server suffixes are
not hardcoded or guessed by splitting underscores.

Recognition requires one positive numeric ASCII TGID and one recognized PLAN.
PERIOD and PERIOD_DAYS remain optional for older clients; when supplied they
are checked and retained. Duplicate, malformed or contradictory markers are
excluded. Empty/unrecognized desc is excluded. Usernames and unrelated notes
do not establish or change ownership. MANUAL=1 does not exclude matching access.

A manually created marked client is managed like bought access. Recognition is not a payment receipt, financial
settlement or referral qualification. It also does not calculate the access
status, grant a period or change the panel.

Old TEST records are not recognized as paid access or imported as new trial
grants. Old trial issuance history will not seed the new eligibility rules.
No old panel record is deleted or rewritten by this component. New trials have a [separate lifecycle](new-trials.md).

<a id="topic-3"></a>

## Verification and remaining work

The initial focused native-read, marker and directly affected existing panel
transport set passed 145 cases. The following current-owner read use case passed
17 additional focused cases. Strict mypy passed the ten changed source files
and the changed lint set passed. Fixtures use invented data only. This
is protocol/component evidence, not installed API or commercial acceptance.
Full latest-head regression belongs to existing GitHub Actions when the PR
is ready; a duplicate full local suite is not required.

`subscriptions.reading.PaidSubscriptions` lists matching accesses for a numeric
Telegram actor and reads one exact current card. It includes valid manual,
expired and disabled paid accesses, rejects foreign or changed current owners,
and checks markers again rather than trusting a prior list or Telegram card.
It requires no payment store or registration. Listing a disabled/expired access
is not a claim that its access is active. The actor is validated before I/O.

The candidate root configuration, runtime client, catalog selection, publication
and purchase target representation now use native facts. The old `/bot/v1/`
configuration and `expected_panel_id` are rejected, not silently remapped.
The assembled branch connects catalog aliases, native URLs, owner-scoped
cards, account history, trial observations, native claim/readback and
rehearsal. The closed proposal remains only in isolated test fixtures.

<a id="topic-4"></a>

## Native group observations

The group-selection component uses the group's exact native name, assigned
node IDs and native IP configuration. It introduces no opaque panel profile ID,
panel enrollment or monotonic client/group revision. Configured node membership
is independent of live node health and whether a node is enabled; zero nodes is
a known local-only configuration. Missing/invalid membership is an error, not
zero. The existing group override wins over the default, explicit zero means
unlimited and disabled native enforcement is displayed as unlimited. The bot
only presents these existing configuration facts; it does not enforce limits or
replace per-client override logic.

The selected observation has a canonical content fingerprint. It detects a
changed observation, including reassignment to different nodes when the count
is unchanged. It does not provide a native monotonic epoch, atomic cross-request
snapshot, compare-and-write lock or historical ABA proof. Reconfirmation must
read again and compare the actual reviewed facts without claiming those missing
guarantees.

Group membership and IP configuration are independent read requests. They run
together with bounded transport, and both are awaited even if one fails. A
failed request cannot leave an unowned background task or silently produce a
publishable group with guessed defaults. Native response credentials and other
bundle fields are discarded by the narrow projections.

The focused group-fact and directly affected native-client set passed 87 cases;
strict mypy passed the two changed source files and their Ruff checks passed.
No native schema, worker, token scope, client metadata or enforcement behavior
changed. Catalog form storage, runtime/configuration and Telegram selection now
use these native observations; live test-host conformance remains required.


The optional native IP status fields `client_created_at` and `last_exceeded_at`
are interpreted only as panel facts. Zero is no recorded confirmed excess; a
missing or null value on an older or unavailable panel is unknown. The customer
card and the staff card compare the identity from the list, IP observation and
exact detail before displaying telemetry. The staff profile shows managed
subscriptions, including inactive ones, with active subscription totals
unchanged, effective IP policy, observed active IP count, latest confirmed
excess and the existing native `onlineAt`. History can still be read when
enforcement is disabled. There is no bot-side observation, stored IP history,
periodic polling or automatic excess notification.

Full client detail may include `subscription_fetches`: last successful native
configuration GET in Unix seconds for each supported format. It is not proof
of app installation or traffic. Zero means no fetch recorded since tracking
started; absence means unavailable. The staff card reads this from the same
verified client detail; no background reads or per-format bot logs.

Staff status uses the identity-checked detail. Only a confirmed quotaPaused flag distinguishes a quota pause from an unexplained disable at the traffic limit. Invalid fetch dates are omitted per format. Missing or unusable history displays as unavailable. Zero means no recorded fetch since tracking began. Required access fields retain strict validation.
