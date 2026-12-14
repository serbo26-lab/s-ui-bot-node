# Payment intake and reconciliation runtime

## Explicit activation

Optional `payments` configuration starts the authenticated callback inbox and
independent reconciliation mechanism. It does not expose checkout, create
invoices, apply access, release holds or send notifications. These effects
require their own complete application workflows.

Omitting `payments` disables the runtime: no provider credentials are read, no
HTTP listener opens and no reconciliation task starts. Configuring only
`payments.provider` enables polling without callback HTTP. Adding `payments.http`
enables intake. Validation reads no credential files and opens no database.

The prototype enters this context only after its dedicated test-bot identity
and existing Telegram webhook checks succeed. Production and its token are
excluded. Provider credentials must belong to an authorized test integration.
No real payment collection is enabled by the prototype.

These optional TOML sections belong in the existing protected configuration.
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

Apply migrations 1–32 through explicit initialization before activation. This
runtime adds no migration and leaves existing definitions unchanged. Credential
files are loaded once at startup into a shared validated snapshot for the inbox,
queue and provider client. Restart after controlled rotation; replacing files
cannot mix accounts or secrets in one process. Missing or invalid files fail
startup with a redacted diagnostic.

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

## Verification and limits

The 155-case local adapter, lifecycle, configuration, client and database set
passed at 98% combined runtime/database statement and branch coverage. Native
local TCP and SQLite exercise HTTP parsing, commit failure, writer contention,
timeouts, admission, duplicate authorization headers, streaming limits and
redacted errors. Composed cases run HTTP through SQL and the worker to a verified
receipt using the real provider client with synthetic HTTP responses. Poll-only
work, rotation, failed binds, cancellation, duplicate starts, context errors and
prototype identity/webhook guards are covered. No live provider request occurred.

These are component results, not full commercial acceptance. Test-host deployment,
TLS/provider callback registration, terminal-unpaid closure, late-payment
transitions, hold release, serialized panel application, referrals, reversals
and customer checkout remain separate work.
