# Implementation status

[English](status.md) | [Русский](status.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

## Subscription names in client apps

Migration 72 adds templates and verified label receipts to the bot database only.
Open a tariff or the trial settings and select **🏷 Название подписки**.
Enter a single line (up to 100 characters), for example `Team VPN — {tariff} {suffix}`.
The preview uses a sample identifier. The actual suffix is four uppercase hex
characters derived from the technical name, not a unique identifier. The expanded
label is limited to 256 characters. S-UI controls any additional prefix via
`subRemarkPrefix`. Apps may cache names or retain a user's local override.

New access uses the template at issuance. Renewal keeps the current name.
Conversion and plan changes use the destination template, clearing a previous
bot label if the destination has no template. Nonempty manual labels survive.
Label mismatch alone does not trigger another paid operation. Ownership is
recorded only on exact readback. No technical name, URL or key is rotated.

Saving or clearing a template does not update existing clients. With conditional
writes enabled, review the counts and confirm a separate update. The bot checks
the selected group and paid markers or the current trial grant, skips unresolved
operations and rechecks the reviewed set. A changed set needs a new review.
Individual saves preserve traffic and are verified separately. After interruption,
review again. Unknown nonempty labels are left untouched, including writes that
could not be confirmed. Stand acceptance of this editor is pending.

Subscription FAQ selections are drafts until saved. Removing the last shortcut
leaves its FAQ article intact. Save directly or review the draft first. Reloading
the saved selection discards local changes. Existing FAQ revision checks apply
to both save paths.

Completed purchases, renewals and plan changes share operation-specific text
between the order detail and delivery notification. Staff retain payment
verification on completed orders. Empty proxy lists omit page numbers.
These presentation changes use SQL content synchronization and need no schema
or panel changes.

When shutdown races with SQLite connection setup or teardown, cancellation
takes precedence over the SQLite exception. The original error remains available
as the exception cause. A cancelled periodic worker does not schedule another
cycle even if its callback handles cancellation internally.

Migration 71 lets customers and administrators release an unpaid invoice
immediately. See [local closure](local-order-closure.md) for the distinction
between a local decision and a terminal provider response.

<!-- contents -->
**Contents**

1. [Review sequence](#topic-1)
1. [Startup and data](#topic-2)
1. [Gates recorded for the reviewed candidate](#topic-3)
<!-- /contents -->

**Integrated version 1cfbc205.** The [bot in #109](https://github.com/serbo26-lab/s-ui-bot-node/pull/109) uses schema 69, requires payment and fulfillment for new referral awards, enforces a one-ruble period minimum and preserves a manual suspension during technical operations. See [upgrade and recovery](operations.md). The historical acceptance results below still refer to the earlier builds.

The earlier reference revision was `416a7def` (schema 68). PR #106 aligned migration previews with conditional link reconciliation. PR #107 updated support replies, quota display and migration rechecks. Review [SQL upgrades](stock-upgrade.md),
[settlement checks](settlement-and-renewal.md), [support](support-input.md)
and the [offline catalogue](screen-catalogue.md) for the latest changes.

[PR 105 corrections](pr105-corrections.md) covers migrations 62 and 63.
Migration 63 records native responses separately from observed state.
Conditional writes require a compatible build of the panel API introduced
in panel PR #47 and explicit configuration.
Earlier acceptance statements below apply to their recorded revisions.

PR #105 merged at ebc957c2 with the same tree as 00724b6e. The assembled review branch was `fix/bot-review`, based on #104 at
`efee11b26e12` and compared directly with `main`. Use the exact
reviewed head, including its recorded ancestors. Do not select unrelated
branch tips. The [function register](acceptance.md) tracks F01–F32. Earlier
live observations apply only to the versions and scenarios originally tested.
The [candidate audit](final-audit.md) distinguishes local native results,
simulated dependencies, unsolved implementation gaps and later acceptance.

<a id="topic-1"></a>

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
PR #82 and f1a530e are ancestors of the integrated stack. Release acceptance remains separate from the merge.

<a id="topic-2"></a>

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

<a id="open-gates"></a>

<a id="topic-3"></a>

## Gates recorded for the reviewed candidate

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
