# Administrative monitoring

[English](monitoring.md) | [Русский](monitoring.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Periods and identity](#topic-1)
1. [Observed actions](#topic-2)
1. [Confirmed money](#topic-3)
1. [Completion boundaries](#topic-4)
<!-- /contents -->

The section is a compact business report. The overview and actions/sales view cover users, observed actions, executed sales and confirmed money for Today, 7 days, 30 days or All.
It is the first administrative entry. Technical subsystem dashboards and another
payment-status screen are outside this scope; waiting/error details belong to the
payment directory.

The assembled candidate connects period calculation, observed-action storage,
existing user/verified-money reads and one SQL-backed administrative card. It
adds bot migration 48. Revision `7bbf0c7` applied it on the isolated stand after
3,129 tests passed in Actions at 94% coverage and Sonar reported zero unresolved
issues with an OK gate. The upgrade preserved 79 predecessor bot tables,
the prior profile, native clients and the panel schema.

<a id="topic-1"></a>

## Periods and identity

Today starts at midnight in the bot display timezone. Seven/thirty days include
the current calendar date and the previous six/twenty-nine dates; they are not
rolling multiples of 24 hours. UTC bounds are calculated after resolving the local
calendar date, including daylight-saving changes. The upper bound is the report's
observation time. All has no invented historical lower bound.

The report reuses `customers`, the same registry used by `all_known` broadcasts.
Total known users and current messaging unavailability do not change with the
selected period. The unavailability predicate is shared with `KnownUsers`, including
newer real activity and reachability observations. New users use known first-seen
dates. Active users use their latest bot interaction, not a VPN connection or
traffic counter. Unknown first-seen dates remain unknown. All omits new/active
lines instead of duplicating the current total.

Configured administrators are excluded from this summary by Telegram identity,
including their historical observations and money. Their records remain available
in the financial directory. No separate user registry or username matching exists.

<a id="topic-2"></a>

## Observed actions

The agreed events are start/menu, FAQ/connection instructions, profile/referrals,
support, purchase/renewal entry/preview/payment actions, tariff-change entry and
trial entry. Event count is not unique-user count. A bot-owned observation stores
only kind, Telegram identity, update identity and observation time. No message
content, connection key, search query, token or provider payload is retained.
Repeated delivery of the same kind/actor/update is idempotent.

Each source has an explicit tracking start. Activating a source again cannot
backdate its coverage or imply missing older events were collected. An inactive
or future source returns unavailable, not zero. Finite periods expose whether
tracking began after their lower bound. All retains an explicit incomplete-history
boundary. Only instrumented actual application entries may activate sources;
prototype commercial placeholders must not manufacture a sales funnel.

Activation records the first reliable observation time for every current
entry in monitoring/tracking.py. This includes profile, invites, purchase and
renewal steps, opening a change and the contextual subscription instruction.
The latter requires a current published page and a real update identifier.
Hidden or withdrawn shortcuts do not contribute. The record identity includes
the event and the update, preserving idempotence. Administrator activity is
excluded from the user report. Recording does not infer a sale or delivery.

The first administrative entry opens the card. Four period buttons and refresh
replace the same message, retaining the home parent. Stored navigation survives
composition restart; stale or foreign controls cannot change another actor's
card. All headings, explanations, missing-value markers and button labels come
from SQL content, with native entities and seed-preservation semantics.

<a id="topic-3"></a>

## Confirmed money

The report reads existing `payment_receipts`, joined to the original order and
customer in one bot snapshot. A bound invoice, provider observation without a
verified receipt, free operation or manual unpaid authorization is not money.
The time is the bot's immutable verification time, not order creation or an
invented provider settlement date.

The sum is the verified order value in RUB minor units. Customer-paid provider
fees and rounding are retained in the financial source but are not order revenue
or an inferred merchant payout. Aggregation uses Python integers and bounded
cursor batches, with no floating-point amount conversion or SQLite `SUM` overflow.
An order/receipt amount or currency/scale inconsistency makes the observation
unavailable. Reading creates no invoice, receipt, access, refund or hold release.

An activated historical import can contribute known verified, received, executed and refunded amounts or events by their respective dates. An unknown received total is tracked separately. The [migration guide](migration.md) describes the conditions. Import of actual historical records remains unverified. The UI must identify the
available saved history; a zero in this ledger is not proof of no earlier payments.
Historical excluded payment experiments are not part of this product or report.

<a id="topic-4"></a>

## Completion boundaries

Executed purchase, renewal and tariff-change counts require authoritative bot
application facts. Verified money is not such a fact, and current native access
cannot prove which order caused it. No parallel execution journal is added merely
to populate monitoring. The integrated projections read the corresponding commercial application records.

Migration 48 adds a nullable bot-owned trial confirmation timestamp. The existing
successful grant result records it in the same transaction, after authoritative
native readback. A repeated reconciliation cannot move that date. Reservation
time is never used to date issuance. Historical issued grants retain a null
timestamp: All includes them with partial coverage, while finite-period issuance
is unavailable. Started/recovery grants make the observed result partial until
their existing reconciliation resolves the uncertainty. This changes neither
native issuance semantics nor the panel schema.

Refund amounts use recorded adjustments, including confirmed cumulative increments. Do not infer a full refund from a later dispute or negative provider status. Inspect the original [settlement evidence](settlement-and-renewal.md) for missing or contradictory observations.

The Telegram Desktop rehearsal exercised the first admin entry, all four periods,
in-place refresh, the saved All period after a service restart and return to the
original menu in the same message. The service reported zero automatic restarts.
Focused tests also cover unavailable sources, SQL entities and permissions.

F31 remains Connected. Ordinary-customer action counts, genuine trial completion
and unavailable-source behavior still need live acceptance. The assembled service also reports commercial execution and verified
adjustments separately from the original observations. Live merchant evidence
and actor coverage still require acceptance.
