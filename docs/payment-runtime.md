# Payment intake and reconciliation runtime

[English](payment-runtime.md) | [Русский](payment-runtime.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Explicit activation](#topic-1)
1. [HTTP boundary](#topic-2)
1. [Scheduling and ownership](#topic-3)
1. [Historical checks for the original adapter](#topic-4)
1. [Historical dedicated test-host acceptance at schema 32](#topic-5)
<!-- /contents -->

<a id="topic-1"></a>

## Explicit activation

The dedicated test entry can omit `payments`. In that case credentials,
listener, checkout and provider reconciliation are absent. The release service
requires provider credentials and the native panel. With provider settings
alone the worker uses polling. Adding payments.http enables callback intake.

Both entry points check the expected Telegram identity and existing webhook
before activating payment processing. Supplying integrations can create
real transactions and issue access. Use only separately authorized sandbox
services for tests. The callback layer records signals, independent provider
reads establish evidence and separate workers handle grants and notices.

Use these TOML sections in the protected configuration. The provider section is mandatory in service mode.
Paths are illustrative; secret contents never belong in the repository.

```toml
[payments.provider]
merchant_id_file = "/etc/s-ui-node-bot/secrets/test-merchant-id"
secret_file = "/etc/s-ui-node-bot/secrets/test-provider-secret"
timeout_seconds = 15

# Omit this section to reconcile without opening a callback listener.
[payments.http]
bind_host = "127.0.0.1"
port = 18766
path = "/payments/platega"
request_timeout_seconds = 20
busy_timeout_ms = 3000
max_inflight = 16

[payments.worker]
interval_seconds = 5
batch_size = 8
wake_limit = 256
```

The installation baseline uses schema 68. The corrected wheel upgrades it to 69 and requires a receipt and fulfillment for new referral credit. Keep existing awards for review. Back up the previous application and
its matching database before running initialization. Migration 61 settles
eligible refunds that predate a service attempt. Migration 62 separates
dismissal and expiry from payment evidence. Migration 63 stores the native
command outcome independently of card readback. Missing evidence on a
historical attempt must be reviewed before an automatic reversal can proceed.
See [service startup](service.md) for admission and recovery.

Omitting the provider leaves prior authorizations in place. A configured
panel can still receive access changes and corrections from the bot. Inspect
existing obligations and isolate the integrations before rehearsing a restart.

Credential files are loaded once at startup into a shared snapshot for the inbox,
queue and provider client. Restart after controlled rotation; replacing files
cannot mix accounts or secrets in one process. Missing or invalid files fail
startup with a redacted diagnostic.

<a id="topic-2"></a>

## HTTP boundary

The default listener is loopback-only plaintext HTTP. An externally reachable
callback requires a separately reviewed TLS reverse proxy, firewall policy and
provider registration. The application installs or modifies none of these.
Do not expose plaintext intake publicly. Bound upstream connections, headers,
body size and read time: application admission does not bound idle TCP clients.
Disable proxy logging of callback bodies, authorization headers and secrets.

Only POST on the configured path is accepted. Exactly one merchant header and
one secret header are required, case-insensitively. Authentication precedes
application body reading. JSON content type is required; compressed bodies are
rejected and aiohttp automatic decompression is disabled. Streaming input is
limited to 64 KiB, including requests without Content-Length. The shared decoder
rejects duplicate JSON members, invalid numbers and malformed known fields.

| Response | Meaning |
| --- | --- |
| 200, empty body | Normalized event and reconciliation signal committed |
| 400 | Invalid callback JSON or known fields |
| 401 | Missing, duplicate or invalid credentials |
| 413 | Body exceeds the streaming limit |
| 415 | Unsupported content type or encoding |
| 503 | Capacity exhausted, deadline exceeded or database failure |
| 500 | Unexpected local failure; logs retain only the exception class |

Unknown paths/methods use 404/405. The request deadline defaults to 20 seconds
and cannot exceed 25. SQLite writer waiting defaults to three seconds, cannot
exceed five and must fit inside the request deadline. This shorter connection
budget leaves the normal database's 30-second busy timeout unchanged. Admission
defaults to 16 concurrent authenticated requests and cannot exceed 64.

No provider request runs inside callback intake. A 200 response acknowledges
transport acceptance, not financial verification or access delivery. A failed
post-commit wake hint still returns 200: durable SQL retains the work. Provider
redelivery is safe. Subscription-status events are stored without being treated
as payment transactions.

<a id="topic-3"></a>

## Scheduling and ownership

The worker consumes the same durable queue for callbacks and independent polls.
Bounded, deduplicated UUID hints accelerate work; overflow drops only a hint.
Every cycle reserves at least one general due-work slot. Not-yet-due incomplete
hints remain available. Work runs sequentially in bounded batches, with at least
one second between cycles. Durable pacing, claim fencing, backoff and financial
commit rules are in [provider-reconciliation.md](provider-reconciliation.md).

One runtime owns the provider client, optional HTTP runner and worker task. It
starts the listener before the worker. Shutdown stops intake, cancels and awaits
the worker, then closes the client. Partial startup follows the same reverse
cleanup order. Cancellation waits for owned cleanup rather than detaching it.
A cancelled provider read leaves its committed claim for lease-expiry recovery.
Imports and constructors start no jobs.

The adapter follows the installed aiohttp application's explicit runner lifecycle
and test-server facilities. See the upstream
[advanced server documentation](https://docs.aiohttp.org/en/stable/web_advanced.html)
and [testing reference](https://docs.aiohttp.org/en/stable/testing.html).

<a id="topic-4"></a>

## Historical checks for the original adapter

The 155-case local adapter, lifecycle, configuration, client and database set
passed at 98% combined runtime/database statement and branch coverage. Native
local TCP and SQLite exercise HTTP parsing, commit failure, writer contention,
timeouts, admission, duplicate authorization headers, streaming limits and
redacted errors. Composed cases run HTTP through SQL and the worker to a verified
receipt using the real provider client with synthetic HTTP responses. Poll-only
work, rotation, failed binds, cancellation, duplicate starts, context errors and
prototype identity/webhook guards are covered. No live provider request occurred.

PR #70 final head `1443494` passed 2,160 Linux CI cases at 95% coverage, both
required checks and an OK Sonar gate with zero unresolved findings before merge
at `cbc0dea`.

<a id="topic-5"></a>

## Historical dedicated test-host acceptance at schema 32

The reviewed application revision `1443494` was installed after a new protected
online schema-25 snapshot. The direct upgrade to schema 32 preserved all 48
previous tables, their rows and checksums for migrations 1–25. Configuration was
preserved except the release-specific content-file path. The panel process and
binary remained unchanged. Default-off startup opened no callback listener; the
dedicated test-bot identity and absence of an existing webhook were verified.

A separate temporary database on that Linux host exercised the installed wheel
with local TCP and synthetic provider responses. It recovered a claimed unknown
invoice, retained a duplicate callback arriving during the first GET and
completed both generations with two independent reads. Exactly one event,
reference and money receipt remained. The creation hold was preserved. Shutdown
closed the listener, worker task and HTTP client; temporary data was removed.
The running test service stayed default-off throughout. No real payment,
production access, panel mutation or infrastructure change occurred.

This verifies deployment and native composition, not full commercial acceptance.
Upstream TLS/provider registration, enabled process-restart acceptance,
terminal-unpaid closure, late payments, hold release, serialized panel application,
referrals, reversals and customer checkout remain separate work.
