# Implementation status

The local follow-up to PR #105 is documented in
[PR 105 corrections](pr105-corrections.md). It adds migration 62 and requires
separate review of the optional conditional native API in panel PR #47.
Earlier acceptance statements below apply to their recorded revisions.

The assembled review branch is `fix/bot-review`, based on #104 at
`efee11b26e12` and compared directly with `main`. Use the exact
reviewed head, including its recorded ancestors. Do not select unrelated
branch tips. The [function register](acceptance.md) tracks F01–F32. Earlier
live observations apply only to the versions and scenarios originally tested.
The [candidate audit](final-audit.md) distinguishes local native results,
simulated dependencies, unsolved implementation gaps and later acceptance.

## Review sequence

| PR | Included revision | Main review area |
| --- | --- | --- |
| #96 | 757f404d5265 | Trials, administration and runtime foundation |
| #97 | ab2d1a2e3dd7 | Storefront, native purchase and type/upgrade fixes |
| #98 | 757e23af2367 | Shared runtime, #82 links and external source catalog |
| #99 | 3e22083002b4 | Checkout, qualification, profiles and manual service |
| #100 | 277fc649c5de | Readiness, renewal and tariff changes |
| #101 | 02dad00e5cfd | Transfers, adjustments, staff actions and monitoring |
| #102 | 12f939169720 | Offline rehearsal and contextual reminder actions |
| #103 | 1c567362072a | FAQ bindings, interface and staff account navigation |
| [#104](https://github.com/serbo26-lab/s-ui-bot-node/pull/104) | 562c07a075a9 | Application tree, release guards, corrections, inspections and volume cases |
| Cumulative review | 425f11a59c7c | Refund admission, retention, late payment and real native regression cases |
| [#105](https://github.com/serbo26-lab/s-ui-bot-node/pull/105) | 4ffd1b27c3f9 | Resolve the five findings from the first cumulative analysis against main |

The last entry identifies the code tested before the final documentation pass.
Use the tip's CI and analysis results as a separate review gate. Check ancestry
and rerun checks after any retarget, rebase or change to a reviewed head.
Review #82 as part of #98. Its work and f1a530e are already ancestors. Confirm
the owner’s merge decision separately. No production switch, panel patch or
deployment is part of this stack.

## Startup and data

Read [service](service.md), [cloud acceptance](cloud-acceptance.md),
[panel contract](panel-contract.md) and [migration](migration.md). The bot
migrates only its own SQLite database. Preserve published checksums. The
integration adds external sources (51), referrals (52), service authorizations
and delivery (53), access decisions (54), maintenance (55), adjustments and
alerts (56), staff closures (57), staging (58), instruction pages (59) and
correction evidence (60). A staged database cannot serve traffic.

## Open gates

- F19 retention is an assessment. Conditional deletion is unavailable.
- F30 source checks and assignments do not install links in native clients.
- Preservation of two zero current counters is unsafe with the available
  save semantics. Unknown effects and ambiguous reversals require review.
- F32 needs the actual legacy mapping, archive reconciliation and a controlled
  transition of outstanding work and media. Staging is intentionally closed.
- The designated panel, actual agents, merchant and Telegram clients still
  require the grouped pass in [the audit](final-audit.md).

Older revision-specific results remain in the [ledger](implementation-ledger.md)
and [previous status](history/status-before-release.md). They do not certify
this candidate.
