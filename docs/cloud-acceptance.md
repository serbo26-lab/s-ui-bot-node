# Integrated bot candidate

[English](cloud-acceptance.md) | [Русский](cloud-acceptance.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Original and conditional panel profiles](#topic-1)
1. [Historical baseline](#topic-2)
1. [Observations](#topic-3)
1. [Gates](#topic-4)
1. [Native membership and integrated checkout](#topic-5)
1. [Repeatable volume cases](#topic-6)
1. [Reproduction on a fresh machine](#topic-7)
1. [Optional Linux observation](#topic-8)
1. [Offline upgrades from monitoring and storefront](#topic-9)
<!-- /contents -->

The integrated pair is listed in the [installation guide](install.md). The historical baseline through the retention observations below describes a previous review. Use the [current panel contract](panel-contract.md) for conditional deletion and link changes.

The Native S-UI subscription regressions job runs on pull requests and pushes to main. It builds the pinned backend with SQLite and a minimal HTML entry point for router startup. Six tests exercise format delivery, IP history and renewal with refund across both API profiles using loopback HTTPS and disposable databases. The panel frontend requires separate acceptance.

<a id="topic-1"></a>

## Original and conditional panel profiles

Build the review pair from the selected backend and its recorded frontend.
Use a dedicated local sandbox and a trusted executable. The native harness
runs both profiles against fresh disposable panel stores when invoked with

```sh
SUI_TEST_BINARY="$(cd .. && pwd)/sui" SUI_TEST_CONDITIONAL=1 \
  uv run --no-sync pytest -v tests/stand --tb=short
```

Omit `SUI_TEST_CONDITIONAL` for the older panel baseline below. Check the
reported test IDs for `original` and `conditional` when running both profiles.
Each profile covers subscribed content, purchase, retained trial conversion,
separate purchase alongside an expired trial, native edits, refunds and
service startup. The paired checks add zero-current-traffic preservation
with nonzero totals, stale revision rejection, assignment and removal of
External Links and External Subscriptions, and expiry-based deletion of an
issued trial. The original profile must omit both automatic workers.

For paid changes on disabled cards, check the two profiles separately.
The original client cannot establish the version of a pause. It must refuse
the quote before creating an order. With conditional writes, read the
pause version from the guarded card and verify the purchase, reactivation
and replay. A refund can restore the business fields with a new revision.
Check all fields, including counters, and check the revision transition
separately. An untouched card must retain its revision as well.

The source test uses an ordinary native save to establish group assignments
for a client seeded directly into the disposable fixture. A links-only edit
must not silently repair inconsistent node assignments. It then tests a stale
revision after an independent manual link change, the exact approved loopback
URL and revocation on restart. The client counters and unrelated rows must
match after each operation. The fixture never reaches a remote panel.

<a id="topic-2"></a>

## Historical baseline

The review order is #96, #97 and then the integration branch. The latter
includes the native-link work of #82 and the external catalog at f1a530e.
Review those diffs once. Do not separately reapply overlapping migrations.
Upgrade through the original 1–50 checksums. The integrated catalog and
input schema start at 51. A pilot database made from an unpublished
external-only branch is not an accepted migration baseline.

The opt-in test in tests/stand uses an independently compiled panel binary.
For the current pair follow the [installation pins](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.md#topic-2). To reproduce the historical run below use backend 1104c5929694359a0c5997ab8b3b71536a4082e1 and its recorded UI
gitlink c0454f0c783c1ed8a36bb3b0bfae40510800d488. The independently checked
frontend main was 4753e2010034bacd70a6293bc2c8a270ec59e720. Build the pinned
UI with npm ci and npm run build, place dist contents in web/html, source
build-tags.sh in the backend checkout and build main.go with the test tags
and ldflags. Set SUI_TEST_BINARY to the absolute resulting binary path and
run pytest -q tests/stand. The harness requires openssl and free loopback
ports. Only test setup knows the disposable SQLite fixture. The application
has no access to the panel filesystem. Use an isolated environment.

<a id="topic-3"></a>

## Observations

The real fork served the synthetic enabled subscription through HAPP and
Clash, both HTTP 200. HAPP returned 400 for a disabled client. The URL base,
directory, individual read, create and readback used the real native API.
This does not identify the cause of the historical deployed failure. Inspect
the enabled flag, name, effective subscription base and exact format on the
authorized test installation during later acceptance, without logging URLs.
No panel patch was needed for these reads.

<a id="topic-4"></a>

## Gates

No credentialed Telegram, provider, or deployed panel calls in this run.
The grouped Telegram pass must use the dedicated bot, two authorized
customers and an admin. Check private routing, stale buttons, native entity
rendering, copy limits and restart behavior on actual clients. On a disposable
panel verify traffic, IP observations, native node effects and trial retention.
Use the designated merchant sandbox to compare verified amount, currency,
transaction, reconciliation and refunds. Never infer live verification from
component checks or paid status. No cutover is authorized by this document.

<a id="topic-5"></a>

## Native membership and integrated checkout

A synthetic node with group membership but no whole-node compatibility
returned unknown_node during native Save. At this panel revision,
nodes/client_assignments.go validateWholeNodeSelection requires assignment
mode node, protocol 2 and a positive template target version for every member.
The existing GET nodes response supplies those fields. Require at least one
enabled member for new sales and trial issuance. Membership count alone is
informational. This does not certify remote traffic or agent health.

The opt-in suite now combines aiogram updates and bot SQL with the real
native HTTPS API. Both a new purchase and a retained trial use a fake
merchant transaction and fake Telegram delivery, repeated confirmation
and two separate worker instances. Assert one provider request, one
resulting client, retained identity where applicable and a visible card.
Repeat with a past-retention trial still in S-UI. Assert a separate paid
identity and compare the old card before and after. For a full pre-send
refund assert no native write, a terminal outcome and a fresh invoice
despite repeated confirmation. Use invented provider responses only.

### Reassignment and retention

Migration 55 adds bot-only transfer approvals and client progress. Use Sales,
open a non-draft tariff and select its group move. Review the old and new names,
the marker-scoped count and the unsafe count. A stale or unsafe review cannot
apply. Saving commits the desired binding and the queue together. The bounded
worker reads the current destination and client again before claiming each
native edit. An interrupted claim is read back only. Inspect unresolved
access_maintenance rows grouped by phase, compare the live client and current
terms on the designated stand and reconcile discrepancies with the owner.
Never reset a claim to pending to address a lost response. An unchanged claim
can represent an unsent or in-flight command. A conflicting identity needs review.

The local native build moved three matching current, disabled and expired
clients while two unmatched clients in the same group were unchanged. A second
pass preserved all observed fields and HAPP content. Synthetic tests also cover
a changed owner, an unknown result, zero counters, navigation and disabled
new-trial inheritance. No test establishes protection against a simultaneous
write by an independent panel operator. Serialize such changes operationally.

Trial preview now counts retained, guarded and overdue records using the
configured retention and observed expiry. The worker follows a changed cheapest
technical basis in pages of eight. Open commercial work takes priority.
Automatic deletion remains off. The native delete service selects by ID without
a conditional identity check. A bot-side reread cannot close that race.

A native migration test stages and replays the synthetic transfer with the panel
already running. It compares all SQLite schema definitions and the entire
synthetic clients table before and after the operation in the test fixture,
checks all five API rows and three matches, rejects another owner, and fetches
both subscription formats. Only the test fixture touches the isolated native
database. No panel file path exists in the importer. The business tests also
cover interruption, conflicting sources, modified candidates, restored copies,
exclusions, unavailable first seen, private notes and reminder suppression.

<a id="topic-6"></a>

## Repeatable volume cases

Run `pytest -q tests/test_dispatch_volume.py --durations=3`. Two independent
reads over 10,000 synthetic subscriptions and 1,000 owners gave 10,000 stable
reminder identities and 999 paid recipients after excluding one administrator.
The broadcast scenario observed 36 additional identities in groups of 12
concurrent writers. Repeated confirmation and recreated workers advanced
the same 37 recipients in batches of 16, 16 and 5 with no repeat on recovery.
For 35 expiring records the virtual clock crossed six observations, including
a repeat within a five-minute slot and the exact expiry boundary. Each received
one last pre-expiry and one expired notice through the fake Telegram transport.

One Linux Python 3.14 run took 16.21 seconds of pytest time. Peak resident
memory was 259212 KiB for the entire test process including both fixtures,
in-memory observations, pytest and captured requests. This is a regression
sample. Real network latency, sustained operation, host memory limits and
provider throttling need a dedicated soak with telemetry.

<a id="topic-7"></a>

## Reproduction on a fresh machine

The harness was run with Linux, Python 3.14.10, uv 0.13.9, OpenSSL, Go 1.27.4,
the pinned frontend and the fork's test tags. Use clean disposable sibling
directories named panel, frontend and bot. Verify both checkouts match the
pinned revisions above. The frontend is the recorded gitlink revision even
if its default branch has advanced. Prepare locked dependency caches in a
separate build step. The test binary ran with the real rendered frontend,
not a replacement web server.

```sh
set -eu
(cd frontend && npm ci && npm run build)
mkdir -p panel/web/html
cp -R frontend/dist/. panel/web/html/
(cd panel && . ./build-tags.sh && go build -mod=readonly \
  -tags "$(tags_for test)" -ldflags "$(ldflags_for test)" -o ../sui main.go)
cd bot
uv sync --frozen --extra dev
SUI_TEST_BINARY="$(cd .. && pwd)/sui" uv run --no-sync pytest -q tests/stand --tb=short
```

Use a private sandbox with loopback networking and deny remote egress for
the native run. Pass only a trusted, locally built executable. The tests
allocate fresh ports and a temporary directory, generate a temporary TLS
certificate and token, create the initial schema with S-UI and seed synthetic
rows in the stopped fixture. They start one panel per case with temporary
configuration and stop it in teardown. Never replace the fixture with an
existing installation. The known identities, groups, old access states and
links are generated by tests/stand/test_native_runtime.py. No credential,
existing database, agent registration or administrator session is needed.

<a id="topic-8"></a>

## Optional Linux observation

With the same isolated binary and no real services, exercise the dispatcher
and workers over two consecutive service lifetimes. The opt-in duration is
per lifetime. Choose 1 to 1800 seconds, for example 180 for a six-minute run.

```sh
SUI_TEST_BINARY="$(cd .. && pwd)/sui" SUI_SOAK_SECONDS=180 \
  uv run --no-sync pytest -q -s tests/stand -k release_startup
```

This rotates ordinary subscriptions, profile and menu requests through
the shared dispatcher with simulated Telegram. Every request needs a reply.
Samples give process descriptor and task counts, peak RSS in KiB and current
WAL bytes. Counts may include temporary network operations. Each lifetime
checks SQLite consistency, foreign keys and shutdown of application tasks.
The resource numbers include the Python test runner, not the panel subprocess.

<a id="topic-9"></a>

## Offline upgrades from monitoring and storefront

Use the reviewed new-bot predecessors for both starting points. Legacy data
exchange follows a separate procedure. Start in the candidate checkout with
frozen dependencies. Use disposable sibling directories outside each checkout.

```sh
set -eu
git worktree add --detach ../monitoring-v48 757f404d526590df784eda3d068ab1304dd53ecd
git worktree add --detach ../storefront-v50 ab2d1a2e3dd7518b3a3fdb55efd707e17cf99e61
uv build --wheel --out-dir ../candidate-wheel
UV_PROJECT_ENVIRONMENT="$(cd .. && pwd)/candidate-env" uv sync --frozen --no-dev --no-editable
uv pip install --python ../candidate-env/bin/python --no-deps --reinstall ../candidate-wheel/*.whl
uv pip check --python ../candidate-env/bin/python
for source in monitoring-v48 storefront-v50
do
  OLD="$(cd "../$source" && pwd)"
  PYTHONPATH="$OLD/src:$OLD" .venv/bin/python tests/stand/upgrade.py ../candidate-env/bin/sui-bot
done
```

The schema 48 predecessor issues a trial on a simulated panel. Schema 50
creates separate funded and applied orders. Each predecessor seeds custom
and empty copy. The harness takes a SQLite online backup, checks migration
counts and business rows, then runs the installed candidate initializer
twice. It compares eleven tables for schema 48 and twelve for schema 50
against the original snapshot, checks database integrity and foreign keys,
and confirms the second initialization is stable. Delivery, referral,
correction and pruning tables must remain empty. A pre-existing trial cannot
acquire fabricated creation evidence during upgrade. The target is schema
69 for this revision. Check the TARGET constant in the matching
`tests/stand/upgrade.py`. Native edit outcomes, refund rechecks and
repeated staff recovery checks also stay empty during these upgrades.
The initializer starts no consumer. Run only trusted builds.
