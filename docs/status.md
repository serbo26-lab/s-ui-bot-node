# Implementation status

Updated: 2026-12-12. Goal remains active. No sub-agents are used.

Progress is measured against these weighted deliverables. Partial credit is
reported only with the completed evidence below; it does not mean a feature is
ready for production.

| Deliverable | Weight | State |
| --- | ---: | --- |
| Architecture and scope with migration constraints | 10% | Draft in current PR |
| Versioned panel contract and gap register | 10% | Proposed contract in current PR |
| Modular foundation, SQL content and validated configuration | 10% | Implemented; local checks pass |
| CI, coverage and successful Sonar quality gate | 10% | In progress |
| Live Telegram prototype and recorded acceptance | 15% | Not started |
| Customer/catalog/subscription scenarios | 10% | Not started |
| Payment, entitlement and referral scenarios | 15% | Blocked by panel contract implementation |
| Support, content and administrative scenarios | 10% | Not started |
| Migration rehearsal and complete test-host acceptance | 10% | Not started |

Verified discovery: the bot repository starts at `fc1bed6`, the panel reference
at `5aceb16`. The test host is reachable over SSH/22 and runs Python 3.14.4.
The supplied token identifies `@AllOriginalVPN_TestBot`, ID `8770568864`.
Its token was not printed or copied into the repository. The test panel service
is `s-ui-panel-lab.service`; no changes have been made to it.

The test bot may have been used for earlier experiments. Check webhook and
polling ownership before deploying; never discard pending updates implicitly.

## Current checkpoint

Branch `feat/project-foundation`. Architecture documents are being reviewed
against the agreed functional source in `bot-sui-audit/stage3.1`. Those files
are advisory; runtime facts and the user's latest instructions take precedence.
Do not import the archived audit, secrets or legacy installer into this project.

Foundation evidence: ordered/checksummed migrations, transactional rollback,
SQL content with revision checks, seed preservation for empty/deleted values,
UTF-16 entity rendering, configuration validation and test-bot identity check.
Sixteen tests cover these behaviors. Formatting, lint and strict types pass
locally; GitHub/Sonar acceptance is still required. There is no polling runtime
or business mutation in this PR.

Next: open the first PR, resolve actual check findings, then deliver a test-only
interface prototype in the next PR.
