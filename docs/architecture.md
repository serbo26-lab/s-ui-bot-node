# Architecture

[English](architecture.md) | [Русский](architecture.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Ownership](#topic-1)
1. [Boundaries](#topic-2)
1. [Durable state](#topic-3)
1. [Text and formatting](#topic-4)
1. [Navigation and security](#topic-5)
1. [Runtime assembly](#topic-6)
1. [Native command evidence](#topic-7)
1. [Assembled service](#topic-8)
<!-- /contents -->

[WARP policy](catalog-group-binding.md#warp) belongs to the bot. S-UI owns
profiles, assignments, registration and routing. Schema 75 stores policy revisions
and the subset of assignments added by the bot on confirmed clients. It adds
no tables to S-UI and no polling job.

The panel adapter emits only a fixed [transport event](operations.md) on failure. The private formatter admits the same finite set. Financial decisions continue to use the stable application error and the saved attempt.

**Review correction.** [Migration 69](purchase-checkout.md) changes two referral triggers in the bot database. The second of a matching receipt and successful application can qualify an order. Existing awards remain intact. [Paid periods](offers.md) start at one ruble. [Access decisions](existing-access.md) distinguish authorized activation from maintenance. The panel owns quota suspension and reset. The bot uses the existing API.

The shared foundation remains in use. The rejected panel storage proposals closed without merging.
No production migration is authorized. The
[panel API reassessment](panel-api-reassessment.md) supersedes the earlier
storage-backed integration assumptions.

<a id="topic-1"></a>

## Ownership

**Late renewals.** The [renewal worker](settlement-and-renewal.md) now checks the full sequence of intervening paid renewals. Tests cover three receipts in different orders, replay, a stale observation, changed lifetime usage and an earlier dispute.

**Access decisions.** For a [paid edit](existing-access.md), the review stores the pause version from `clientForSave`. The observations `pauseVersion` and `quotaPaused` stay outside existing fingerprints. On a pause change, verify the receipt, ownership, terms and original fingerprint with only `enable` allowed to differ. The new operator decision and reviewed revision belong to the immutable single claim. Only the conditional native command goes to the panel. Schema and order admission stay unchanged.

The bot owns customers, offers, prices, period choices, orders, financial
verification, referral accounting, support, content and Telegram delivery.
The panel owns technical clients, generated credentials, subscription content,
access profiles, groups, nodes, certificates, quotas, expiry enforcement, IP
limits and technical reconciliation.

Customer-facing Telegram views share `subscription_label`. It preserves names
through 24 characters and shows the first eight and last four of longer names
around an ellipsis. The label can collide. Selection and notes use the verified
client identity. URLs, orders, panel writes and staff records use the full name.

The bot uses existing native client operations after independently verifying
payment and current subscription ownership. Money and applied access are
separate facts. Timeout or notification failure does not undo a successful
application and is not permission to add a second period. The current native
API does not provide a durable paid-operation result or a universal exactly-once
guarantee; unknown outcomes require reconciliation rather than invented proof.

Schema 63 separates the command receipt from the current card. A rejected
write cannot claim a coincident operator edit. Unknown dispatch can be reconciled
against the exact target without resending the command. An automatic inverse
additionally requires a positive command receipt. The [access contract](existing-access.md)
describes which changes still require review.

The panel database and existing clients remain unchanged during import. There
is no integration/binding/revision/financial registry in the panel. Current
TGID and recognized commercial markers are read from existing structured desc;
manual creation has the same access status and needs no origin evidence.
Customers, orders, attempts and migration evidence live in
the bot database. No client-registration CLI is a migration prerequisite.

<a id="topic-2"></a>

## Boundaries

Use Python 3.14 and aiogram 3.34 for Telegram Bot API 10.5. The initial runtime
is a single application process with SQLite in WAL mode. Blocking database work
is performed through aiosqlite, with bounded transactions and a busy timeout.
No Redis, broker or additional database server is
required for the first deployment.

Feature packages own their domain types, use cases, repository interfaces and
handlers. Shared infrastructure supplies transactions, HTTP, authorization,
content rendering and navigation. Telegram handlers validate input, invoke a
use case and present its result. Business rules do not import aiogram.

| Package | Responsibility |
| --- | --- |
| `config` | Validated settings and secret references |
| `storage` | Connections, ordered migrations and transactions |
| `content` | SQL-backed messages, entities, revisions and template rendering |
| `direct_messages` | Owner-bound administrative text forms and confirmed shared delivery; no support ticket or panel dependency |
| `information` | Explicit public-section visibility, ordered links and configured feedback contacts |
| `features` | Shared root-entry visibility and independent new-action policy |
| `faq` | SQL article tree, stable routes and owner-bound editing drafts |
| `integrations.panel` | Bounded native API adapter, validated projections, redacted errors and stable local references |
| `integrations.platega` | Authenticated payment verification and provider events |
| `users` | One Telegram identity registry, keyset directory and complete paid/new-trial access observations |
| `profiles` | Read-only assembly of actual customer and support facts |
| `restrictions` | Revisioned bot access decisions, reason history and a transactional guard for new customer commitments. Existing payment reconciliation and native rights are independent. |
| `support` | Private tickets, immutable messages, lifecycle rules and delivery intent |
| `catalog` | Offers, equal period choices, native group selections and commercial PLAN aliases |
| `subscriptions` | Current marker-based access reads without panel enrollment or payment provenance |
| `trials` | New issuance eligibility, bot-owned attempts/history, confirmed settings and correlated native trial reads; no legacy trial import or panel enforcement |
| `orders` | Immutable order terms and entitlement operation ledger |
| `payments` | Money events, reconciliation and refunds |
| `referrals` | Qualification, rewards and reversals |
| `reminders`, `broadcasts` | Scheduled notices and administrative campaigns |
| `external_sources`, `telegram_proxies` | Subscription feeds and a separate proxy directory |
| `monitoring`, `migration` | Business observations and staged legacy data |
| `interaction`, `navigation` | Persistent input ownership and return paths |
| `prototype`, `service` | Runtime composition and admission policy |
| `telegram` | Routing, reusable views, navigation and middleware |
| `jobs` | Durable scheduling, retry policy and delivery outbox |

Only implemented packages are created. A package is split when its
responsibilities can be named and tested independently. There is no global
service locator, mutable import-time cache or `utils.py` containing unrelated
business logic.

The read-only [Platega boundary](platega-verification.md) distinguishes provider
observations from verified money. It shares the bounded HTTP body reader with
the panel adapter; neither adapter releases an invoice hold or applies access.
The [payment evidence ledger](payment-evidence.md) binds that verification to
the checked immutable order and stores money independently from access delivery.
The [invoice issuance boundary](invoice-issuance.md) commits a single create claim
before provider I/O and records its result/reference together. Uncertain outcomes
cannot return to a sendable state.

<a id="topic-3"></a>

## Durable state

Store money as integer minor units with an ISO currency and explicit scale.
Store timestamps in UTC. Telegram user IDs are identities; usernames are
mutable attributes. Offers have stable IDs and revisions. Orders snapshot
prices, periods, quotas and relevant terms before payment creation.

The order ledger, payment events and delivery outbox share a local transaction.
Bot attempts retain a stable order identity and before/target/observed state.
A lease is not proof that a remote side effect did not happen. Native API lacks
a paid-operation lookup; successful full-card readback is current-state evidence,
not a unique order receipt. The bot must not quietly add panel state to claim
idempotency or resubmit an ambiguous renewal as if it were proven unapplied.

Do not hold a database transaction while calling Telegram, Platega or the panel.
Use bounded retries with jitter for transient failures. Unknown outcomes remain
visible as pending reconciliation. Cancellation of an invoice does not discard
a later confirmed payment.

<a id="topic-4"></a>

## Text and formatting

Every displayed string, button caption and editable document is stored in SQL.
Versioned resources supply defaults and new keys. Synchronization can also upgrade recognized, unmodified stock copy under the [SQL upgrade rules](stock-upgrade.md). An existing
empty value or tombstone is intentional and wins over the resource. Changing
a placeholder contract requires an explicit migration.

Keep text and native Telegram entities together. Entity offsets use UTF-16
code units. Variables are substituted through one renderer which shifts or
extends entity ranges without dropping supported formatting. Native Rich Messages supply structured headings, fields and actions. All
visible copy comes from SQL. The application does not depend on HTML Widgets.

<a id="topic-5"></a>

## Navigation and security

Persist contextual navigation per user and view: source entity, page, filter
and return path. Check administrative TGID at every protected action. Callback
identifiers carry opaque references, not secrets or unrestricted object IDs.
Stale and duplicate interactions are expected inputs.

Features share one actor-scoped durable input coordinator. Input ownership,
domain transitions and source-update ordering commit together; each feature
registers a local cancellation hook. An edited card's message ID is not a
source-update boundary. See [input-context.md](input-context.md) for ordering,
expiry and migration rules. Whole-update actor serialization starts before
asynchronous filters, so an immediate answer cannot overtake its prompt.
Telegram routing adoption is incremental; FAQ now uses the shared coordinator.

Keep production tokens outside development. Pin the dedicated bot ID and
restrict network egress to the designated test services. Configuration
controls ordinary prototype participants separately from administrators.
Direct-message delivery checks the current recipient policy both at enqueue
and before transmission. Credentials come from private files outside the
checkout. HTTP uses certificate verification and bounded timeouts. Review
[restart safeguards](service.md) before enabling workers with an existing database.

<a id="topic-6"></a>

## Runtime assembly

The composition root constructs settings, database, repositories, use cases,
integration clients and routers. Importing modules does not connect to a network,
seed data or start background jobs. Startup validates schema and configuration;
shutdown stops intake, drains bounded work and closes clients.

The [payment runtime](payment-runtime.md) owns callback HTTP intake and
sequential reconciliation. The dedicated test path can omit it. The service
requires both commercial integrations. Callbacks commit signals before
acknowledgement. Independent provider reads run outside SQL write transactions.

A reviewed snapshot can enter the application queue through verified payment,
a qualified manual authorization or a confirmed equal-rate change. A native
claim is single-use. The purchase and existing-access workers reconcile by
reading the exact target. Delivery has a separate receipt. A proven full
refund can initiate only a proof-backed correction. See
[paid lifecycle](paid-order-lifecycle.md) and [existing access](existing-access.md).

Both entry points can issue real requests when connected. The wheel excludes
the former card demonstrations and the rejected proposal. Protocol regression
fixtures live under tests/support. The application preserves versioned snapshots
and published migrations. No service loads a separate integration client.

The administrative home owns entry-point delegation rather than borrowing a
feature-specific router. FAQ and support use that one root screen. Read-only
support history has an explicitly composed publication worker, sharing update
actor locks and the durable Telegram delivery ledger. Worker lifecycle belongs
to dispatcher startup/shutdown; importing or composing the application performs
no recovery calls and starts no tasks. Bounded automatic closure is a separate
worker operation, paced every 30 seconds. Closure, sender recovery and history
publication isolate failures so one operation cannot starve the others.

Database connection acquisition is shielded from caller cancellation until the
worker thread returns ownership of the actual SQLite handle. A cancelled opener
then closes that handle before propagating cancellation. Connection close also
finishes before task shutdown. This avoids orphaning an in-progress open when
the support worker is stopped; transaction cancellation still rolls back.

Menu refresh intents reference that same durable Telegram delivery ledger. They
are keyed to the existing customer registry and rendered keyboard, with explicit
source-update ordering. The feature adds no second outbox or user registry. Its
runtime adapter must share actor serialization with update intake and recheck the
current role and rendered keyboard before transport. See [menu refresh](menu-refresh.md).

The append-only commercial order ledger stores versioned purchased terms and one
customer-wide creation hold across purchase, renewal and tariff change. Financial
events and application progress must reference the immutable order rather than
rewrite it. This storage boundary is not checkout admission or provider payment
verification; those remain explicit application responsibilities. See [orders](orders.md).

Invoice creation and verified money are separate durable facts. A claimed create
attempt is never automatically resent after uncertainty. Recovery compares an
existing provider transaction with the frozen request, records observations and
verified money atomically, and preserves the original creation result/history.
It neither fabricates checkout URLs nor releases holds or applies panel access.
See [payment-recovery.md](payment-recovery.md).

Owner-scoped financial reads combine those facts in one SQL snapshot. The read
model distinguishes unknown outcomes, known transactions and verified money;
neither a creation phase nor hold absence implies application or permission to
create another invoice. See [financial-order-reads.md](financial-order-reads.md).

Explicit [local order closure](local-order-closure.md) is limited to positive
orders whose provider-create request was never claimed. Actor ownership, proof,
immutable closure and release of only that order's hold commit together. Financial
reads retain that closure separately from money. Uncertain or referenced invoices
cannot enter this path; imports and timers close nothing implicitly.

Independent [provider closure and late-money obligations](paid-order-lifecycle.md)
extend that ledger with checked provider provenance. Receipt insertion enrolls a
stable application identity atomically. Unresolved order history and paid rights
block new reservation/create claims, even without an old hold. Newer callback
generations prevent stale negative closure; a later confirmation preserves both
the original purchased rights and any already-authorized sibling invoice.

Provider callback intake commits immutable transport events and a versioned
reconciliation signal before acceptance. Its independent worker must read the
provider and resolve the frozen order before recording money; callback body
values never supply expected purchased terms. Duplicate delivery can request a
new read without duplicating money. See [platega-callback-inbox.md](platega-callback-inbox.md).

Independent provider reconciliation generalizes that same queue for issued
references without callbacks. It commits a fenced claim before GET, uses the
frozen expected order, and atomically records money, provider provenance and
work progress. Human recovery authorization remains a separate boundary.
See [provider-reconciliation.md](provider-reconciliation.md).


Administrative [broadcasts](broadcasts.md) reuse the same native message plans,
input coordinator, form receipts, customer registry and Telegram delivery leases.
An immutable confirmed recipient list and per-part delivery receipts drive the
result card. Current sender/recipient permissions guard API entry; audience
observations never alter native access or create another panel identity registry.

Administrative [monitoring](monitoring.md) reads the existing customer registry, verified money and eligible archived records. Calendar periods follow the display timezone;
accepted entry events remain separate from application outcomes. Missing history
or an unavailable source is never silently replaced by zero. A shared matched-route
observer counts admitted entries; the existing trial result transaction records
confirmation time. One SQL card reuses durable navigation. Additive bot migration
48 introduces no panel operation, second user registry or financial engine.


The [Telegram proxy catalog](telegram-proxies.md) stores URL metadata in bot SQL.
It shares the existing menu visibility flag and common confirmed forms. Current
paid/new-trial rights use native client reads and expiry, independently of enable
or traffic counters. Failed rights observations expose only public entries.
Browsing and editing cause no proxy-server or native-client mutation.

External-source input parsing is isolated from transport, catalog persistence and
native client application. Downloads validate and reuse DNS answers, verify TLS
and bound both wire and decompressed data. Last-good publication uses a short
source-revision transaction after the download; it never holds SQLite during a
remote call. Pure ownership projection retains native/manual rows outside exact
source markers. These components preserve the agreed source/proxy distinction and
validate complete bounded inputs before publication. With the optional conditional
API enabled, reconciliation rechecks native feed approval against the running
configuration and uses a revision-guarded links patch. The original full-card
edit remains unsuitable for this operation. See [the boundary](external-sources.md).

<a id="topic-7"></a>

## Native command evidence

The purchase and existing-access workers also select review rows with a
positive acknowledgment or an unknown write outcome. They verify the saved
target through the existing readback path. A fresh purchase can also match
its private generated name after an interrupted claim. An existing card or
trial requires transport evidence. A rejection is final for that command.
A transient guarded preflight GET gets one retry before issuing the write.

The payment attention worker reads current financial evidence every 30
seconds. Its only writes use the existing private delivery journal. Each
notification is scoped to the order, administrator, reason and occurrence.
The button verifies the administrator, private chat and delivered message
before opening the normal staff order view. There are no schema changes.

A single bot-side receipt records the response to each claimed commercial
application, correction or maintenance edit. The service stores no native
payload in the receipt. An acknowledgment, a lost response and rejection
have distinct recovery paths. The current native card remains a separate
observation. Refund handling joins both kinds of evidence before considering
an inverse. See [existing access](existing-access.md#command-outcomes-and-verified-refunds).

<a id="topic-8"></a>

## Assembled service

The [service lifecycle](service.md) uses one composition root with distinct
dedicated-test and public admission. The historical package name prototype
remains for compatibility. Both process entry points connect real application
controllers and workers. Test-only card fixtures are packaged solely with
isolated unit tests. Run no parallel intake during a transition.

### Reading the support timeline

A history cursor limits the messages on a particular page. The same read
transaction determines whether later messages are visible to the actor.
Private notes cannot change the customer page boundary. Ticket state, display
receipts and delivery jobs stay independent of this presentation choice.
See [support presentation](support-presentation.md) and
[copy upgrades](stock-upgrade.md).

### Stable source preview

The isolated native inspection compares every native list with the initial
inventory before reducing it to candidates or counts. It also checks each
eligible detail twice, including ordered links. Its transient evidence is
private to one invocation. Read-only inspection
has no capability to activate a candidate. See the [migration guide](migration.md).

**SQLite during dispatch.** One authorized message or button action reuses a connection only across sequential calls from the owning task on the same database. Nested checkouts and other tasks open independent connections. Transactions still commit or roll back individually. Dispatcher and background transactions on the same `Database` instance share a FIFO queue. Reads bypass it. A writer that waits longer than `busy_timeout_ms` in the queue gets `TimeoutError` before starting SQL. SQLite applies its own busy timeout to `BEGIN IMMEDIATE` for contention with other instances or processes. Connections close when that action ends, including cancellation.
