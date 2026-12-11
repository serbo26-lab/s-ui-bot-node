# Development and delivery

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
do not update its test installation or merge another chat's work implicitly.
Pin the panel commit or release used by integration tests and record observed
capabilities. Production is excluded from all automated test and deployment
targets.

The dedicated prototype will run on `177.202.77.234` using test bot ID
`8770568864`. Copy its token from the user-supplied local file into a protected
configuration location through SSH stdin. Never put the token in command-line
arguments, Git, screenshots or documentation. Verify `getMe` before polling.

Configuration files are confined to `/etc/s-ui-node-bot` by default. Local
development can set `SUI_BOT_CONFIG_DIRECTORY` to a trusted directory before
launching; the CLI configuration path must resolve inside it and end in `.toml`.
Paths outside that directory, including escaping symbolic links, are rejected.

Use the [status ledger](status.md) to record actual completed acceptance items,
PRs, check results, deployed revisions and remaining work. Percentages represent
verified deliverables, not time estimates or promises of production readiness.
