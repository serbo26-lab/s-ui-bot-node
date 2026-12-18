# Implementation status

The current schema is 68. Review [SQL upgrades](stock-upgrade.md),
[settlement checks](settlement-and-renewal.md), [support](support-input.md)
and the [offline catalogue](screen-catalogue.md) for the latest changes.

[PR 105 corrections](pr105-corrections.md) covers migrations 62 and 63.
Migration 63 records native responses separately from observed state.
Conditional writes require a compatible build of the panel API introduced
in panel PR #47 and explicit configuration.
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
| [#104](https://github.com/serbo26-lab/s-ui-bot-node/pull/104) | efee11b26e12 | Application tree, release guards, corrections, inspections and volume cases |
| Cumulative review | 425f11a59c7c | Refund admission, retention, late payment and real native regression cases |
| [#105](https://github.com/serbo26-lab/s-ui-bot-node/pull/105) | 4ffd1b27c3f9 | Resolve the five findings from the first cumulative analysis against main |

The final table entry identifies the earlier audit candidate. The follow-up
at `970b8daa7f74` includes all listed changes. Subsequent fixes through
`a2bcd700d735` protect publication, subscription approvals, historical money,
expiry dispositions and native command evidence. The later revisions
`20b56eb`, `b9063f7` and `dd15670` add current direct-message recipient
checks, atomic activation review and a checked wheel for the tested source tree.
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
correction evidence (60), refund settlement (61), lifecycle and migration
safeguards (62) and native command outcomes (63). A staged database requires
explicit, digest-bound activation before it can serve traffic.

## Open gates

- F19 deletion and F30 source reconciliation require the compatible conditional
  API and explicit opt-in. Check actual node assignments, private source
  approvals, original trial evidence and payment holds before activation.
- Preserving a zero pair requires conditional writes. Ambiguous reversals
  stay under review even after a matching card is observed.
- F32 needs the actual legacy mapping, archive reconciliation and a controlled
  transition of outstanding work and media. Staging is intentionally closed.
- The designated panel, actual agents, merchant and Telegram clients still
  require the grouped pass in [the audit](final-audit.md).

Older revision-specific results remain in the [ledger](implementation-ledger.md)
and [previous status](history/status-before-release.md). They do not certify
this candidate.
