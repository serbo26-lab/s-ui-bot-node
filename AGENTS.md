# Repository rules

- This repository contains the new bot, not the legacy control centre.
- Use feature modules with explicit application boundaries. Share rendering,
  navigation, authorization, storage and integration helpers; do not copy them
  into each handler. Create modules when they have a responsibility, not to
  satisfy an arbitrary file count.
- The panel owns credentials, subscription rendering, nodes, certificates,
  enforcement and technical reconciliation. Never add SSH, panel database
  access, generated VPN credentials or infrastructure installers to this bot.
- Treat the panel contract as proposed until its capabilities are verified.
  Missing API operations require a panel PR, not a local workaround.
- Preserve the existing panel database schema and clients during migration.
  Add no bot tables, columns, indexes, views, triggers, mandatory enrollment or
  client-registration CLI. Use existing native API operations first. An API
  extension may expose existing panel functionality through its normal service
  logic; it must not introduce bot registries, workers, enforcement or reset
  behavior. Financial/attempt state belongs in the bot database.
- Accept a native client with a valid TGID and recognized commercial desc
  markers as managed access, including manually created clients. Do not require
  creation/payment provenance or distinguish manual origin. Empty or unmatched
  desc is excluded. Managed access alone does not fabricate a payment/referral.
- Do not migrate old trial accesses or old trial issuance history into the new
  trial system. Preserve panel records; the administrator handles old expiry
  cleanup. New trial eligibility starts with its own new implementation.
- Production is read-only and its bot token must not be used. Runtime work uses
  the dedicated test bot and explicitly designated test host only.
- Keep tokens, personal data and runtime databases outside Git, logs and docs.
- Documentation, tests, fixtures and examples use invented data only. Never copy
  deployment IPs/domains, Telegram identities, account details or workstation
  paths into the repository or PR descriptions. Keep live acceptance details in
  private operational records; publish only revision, method and outcome.
- Persist all user-facing copy in SQL. Seed resources must never overwrite
  existing, empty or deleted content. Preserve native Telegram entities.
- Develop on branches and merge reviewed PRs only after CI and Sonar succeed.
  Never waive analysis findings by excluding application code or weakening tests.
- Write technical documentation in English. Update architecture, contracts,
  operation instructions and the implementation ledger with relevant changes.
- Do not use sub-agents for this goal. Develop the agreed functional blocks,
  reusing existing components. Use small commits and focused local checks inside
  a block; run full CI/Sonar on its assembled candidate. Verify native API
  capabilities and integration behavior on the dedicated stand during development.
  Perform visual Telegram acceptance in one consolidated pass when the bot's
  functional implementation is complete. Do not perform visual acceptance for
  individual blocks or build subsystems before the current block needs them.
- Track the fixed function list in docs/acceptance.md using Not started, Code
  implemented, Connected and Verified on the stand. Do not reuse weighted
  percentages or count green CI alone as a completed user function. Verification
  requires actual Telegram and test-panel API behavior, relevant errors,
  repeated actions and restart recovery.
- For implementation changes, run only the changed module and directly affected
  cases locally. Use existing GitHub Actions for the full latest-PR-head suite;
  do not duplicate a full suite already confirmed by CI. Diagnose failed checks
  with bounded output. Architecture-only work starts no tests.
- While Actions checks a head, take one independent agreed function on a
  separate branch. If it depends on that head, inspect its requirements and
  prepare implementation steps without code edits. Check CI at a natural pause;
  do not idle-poll every few seconds. Keep later changes separate when returning
  to a failed check.

- Include an automated regression test for each reproducible defect. Use
  synthetic fixtures generated in the test suite. Never derive fixtures from
  production or staging records, including redacted exports. Keep acceptance
  regressions offline and runnable in the existing pull request checks.
