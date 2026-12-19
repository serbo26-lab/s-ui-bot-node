# Development and delivery

[English](development.md) | [Русский](development.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

All changes start on a feature branch and are reviewed in a pull request.
Use small commits that describe a complete change. Merge only the exact head
that passed CI and SonarCloud; an older successful run is not sufficient.

CI checks formatting, lint, static types, tests and coverage. Tests must cover
behavior and failures, not mirror implementation details. Financial operations
also require transaction, duplicate delivery, concurrency, timeout and restart
cases. No real payment is needed to exercise a provider adapter.

SonarCloud project: `serbo26-lab_s-ui-bot-node`. The GitHub App is already
connected. The initial empty repository returned a neutral analysis with no
quality result. A neutral/skipped/missing check does not qualify as success.
Track coverage through the test job independently if automatic Sonar analysis
cannot ingest its report. Do not disable findings to obtain a green gate.

The panel is developed independently. Propose required API work as a panel PR;
changes to its test installation or integration of another branch require separate authorization.
Pin the panel commit or release used by integration tests and record observed
capabilities. Production is excluded from all automated test and deployment
targets.

The prototype requires an independently configured private test-bot identity
in `SUI_BOT_TEST_BOT_ID`, matching both configuration and `getMe` before polling.
Keep its value, host, token and acceptance records outside the repository.
Transfer the token to protected configuration through SSH stdin; never put it
in arguments, Git, screenshots, documentation or PR descriptions. A missing
or mismatched test identity prevents intake.

All repository examples, fixtures and tests use invented identities and
reserved example addresses. Live evidence records the checked revision, method
and outcome without naming the deployed host, bot, administrator or workstation.
Current-tree checks and historical cleanup are tracked separately in
[repository-data.md](repository-data.md); passing CI does not establish that
old Git objects or pull-request caches have been purged.

Configuration files are confined to `/etc/s-ui-node-bot` by default. Local
development can set `SUI_BOT_CONFIG_DIRECTORY` to a trusted directory before
launching; the CLI configuration path must resolve inside it and end in `.toml`.
Paths outside that directory, including escaping symbolic links, are rejected.

Use the [status ledger](status.md) to record actual completed acceptance items,
PRs, check results, deployed revisions and remaining work. Use the recorded status of each function. Avoid weighted completion percentages and unsupported claims of production readiness.

The service requires provider reconciliation. HTTP callbacks are optional. The isolated test entry can omit payment settings. See [payment runtime](payment-runtime.md) for activation, callback limits, credential rotation and shutdown. Tests use local TCP, native
SQLite and synthetic provider responses; they never need production credentials.

## Candidate verification

Use [the integrated baseline](status.md) to review ancestry, then follow
[the isolated harness guide](cloud-acceptance.md). Keep generated identities
and mock external services separate from operational records. The GitHub
workflow skips only opt-in native tests when the panel binary is absent.
Record their outcome separately. Use the complete reviewed head for quality
checks. Track every stated boundary in [acceptance](acceptance.md) and attach
a new revision and method to any later live evidence.
