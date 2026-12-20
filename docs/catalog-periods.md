# Independent period editing

[English](catalog-periods.md) | [Русский](catalog-periods.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Staged values](#topic-1)
1. [Input and save lifecycle](#topic-2)
1. [Verification and remaining delivery](#topic-3)
1. [Telegram presentation in progress](#topic-4)
1. [Candidate route and input integration](#topic-5)
1. [Dedicated Telegram acceptance](#topic-6)
<!-- /contents -->

> Historical implementation record. Status and pending checks below refer to the indicated revision. For current controls see [running the catalog](offers.md) and [acceptance](acceptance.md).

Status: domain implementation merged in PR #39; the PR #40 period interface
passed dedicated Telegram acceptance at runtime revision `b78be80`. Schema 19
is deployed after a verified online schema-18 backup. Applied migrations 1–19
are now immutable. Final documentation checks and PR merge are pending;
publication, group selection and customer checkout remain open.

<a id="topic-1"></a>

## Staged values

Every period has independent days, RUB price, quota, automatic-reset policy and
availability. There is no base period or derived additional period. New forms
start with unspecified duration, price and quota. A new period is not valid
until those choices are explicit; unset quota does not mean unlimited.

`PeriodValues` parses positive whole days and at least one RUB with at most two fractional
digits, accepting a decimal comma or point. It stores price in integer minor
units without binary floating point. Finite quota input uses GiB, represented
as GB in the Russian interface: one unit is 1,073,741,824 bytes. Up to nine
decimal places are converted using integer arithmetic and rounded to the
nearest byte, with half bytes rounded up. Zero and values outside SQLite's
positive integer range are rejected. These are storage/input bounds; verified
panel and expiry bounds remain publication/checkout responsibilities.

Enabling reset requires finite quota. Its interval must be explicitly entered
before Save. Selecting unlimited quota clears the staged reset policy. Changing
duration does not recalculate price or quota, and editing one period does not
change sibling terms. No paid subscription or issued order is changed here.

<a id="topic-2"></a>

## Input and save lifecycle

`PeriodEdits` uses the shared `InputCoordinator`. One durable form retains
partial values, source context, stable offer/period keys, expected offer revision,
current field and form revision. Creation derives the period key from the form
ID. Existing-period forms preserve its original key. Form lifetime is at most
one hour and is bounded by the originating view.

Beginning a form verifies the actual administrative source binding in the same
transaction as input replacement. Field selection starts text intake; valid
capture stages a value and stops intake. Invalid input retains the prompt while
advancing update ordering. Toggle and quota choices also stage values only.
No period is inserted or edited until explicit Save.

`interaction.forms.FormSessions` is used by both metadata and period editing.
It centralizes owner/current-input checks, revision/phase guards, saved-result
replay and concurrent-save recovery. A replay cannot end a newer input, but it
advances the actor's update barrier so an older answer cannot attach to it.

Save calls the existing transaction-local `catalog.draft_store` command.
Catalog mutation, parent revision, saved-form receipt, input completion and
source-update ordering commit together. Failure after the catalog write rolls
them all back. A concurrent catalog edit conflicts and retains staged terms.
Receipts refer to catalog keys logically; they do not become commercial usage
references or recreate a later-removed unused period. Removal remains a separate
feature requiring full usage guards and confirmation.

Cancel/menu exit leave catalog data intact. A cancelled/expired/wrong-owner form
cannot be applied. Saved-form replay and Cancel preserve a newer feature's input.
Presentation and contextual return remain responsibilities of the forthcoming
Telegram adapter and existing navigation/screen receipts.

<a id="topic-3"></a>

## Verification and remaining delivery

The shared-session extraction passed 49 metadata/UI/value cases. The expanded
catalog/period/upgrade/customer/WAL set passed 91 cases. These include real
SQLite concurrent confirmations, rollback after an injected receipt failure,
explicit field validation, stable-key editing, sibling preservation, conflict,
owner/expiry/source-role checks and cross-feature update ordering.

The period/value/schema-18 upgrade set subsequently passed 42 cases. Following
shared cancellation extraction, 36 metadata/UI/period/upgrade cases passed.
The upgrade retains a pending formatted metadata preview and existing period
terms, survives migration rerun and then completes the original metadata Save.
Ruff and strict typing pass across 218 source files.
CI/Sonar, bounded period projections, actual Telegram controls and live
restart/return acceptance remain required. This component alone earns no
additional completion percentage.

Initial Linux CI at `44bbbc4` passed all 1,002 tests with 94% coverage. Sonar
feedback was addressed without changing numeric-input semantics: the decimal
pattern uses explicit ASCII matching, and exception fixtures are prepared
before the call under test. The focused period/value set passed 42 cases after
the first correction; the final expiry/foreign-feature case passed afterward.
Every final PR revision must still pass both required checks and the quality
gate with zero unresolved findings before merge.

Final PR #39 head `42c9c60` passed all 1,003 CI tests at 94% coverage, both
required checks, an OK Sonar quality gate and zero unresolved findings. It
merged at `f99af36`. Schema 19 remains undeployed and editable.

<a id="topic-4"></a>

## Telegram presentation in progress

The next branch implements bounded position/key period projections, exact
period cards and SQL-backed numeric prompts/review. Lists and cards read only
the selected draft label and periods in one local snapshot; lists omit offer
descriptions. New-period controls retain the current parent revision. Native
navigation state contains identifiers, revisions and cursors rather than copy.

Review shows unspecified fields explicitly and exposes Save only when the
complete staged terms validate. Reset controls appear only for finite quota;
enabling reset requires an interval. Quota input offers an explicit Unlimited
choice. Each prompt/review retains the tariff's full literal title. Money and quota labels use integer arithmetic. The stock preview, catalogue,
checkout, trial and access card choose a binary unit and retain enough decimal
places for the displayed limit to round back to the original byte count.
For example, 1,001 and 1,004 GiB stay distinct. Standard whole values omit
trailing zeros. The nine-place input limit is unchanged. An arbitrary native
quota may need ten places in GiB. Usage counters keep compact labels. Custom
limit fields receive a number in GiB with no extra suffix. No display step
changes stored bytes, prices, orders or applied allowances.

The initial query set passed 10 cases. The expanded query/presentation set
passed 16 cases; strict typing passes across 222 source files. These are local
renderer/projection checks, not real Telegram interaction acceptance. Route,
input and composition integration were subsequently implemented as described
below. CI/Sonar and dedicated restart/return acceptance are next.

<a id="topic-5"></a>

## Candidate route and input integration

The offer opens a bounded period directory. New periods start a staged review;
existing periods have a read-only card followed by an explicit Edit action.
Creation Save opens the actual new period card with the original list as its
parent. Edit Save restores its source card and list parent. Cancel, Back,
pagination and refresh rebuild current facts while retaining the stored origin.
Every route rechecks current administrative permission and the stored view role.

Metadata and numeric input share `TextFormInput`, bound administrative-origin
validation and contextual form exits. Registered handlers keep the named
`input_context` and `event_update` parameters required by aiogram injection.
Non-text and invalid numeric replies keep their prompt. Text sent to a review
advances update ordering and explains the field buttons without changing terms.
Any surviving action on a saved form resolves its validated saved receipt,
advances update ordering and leaves a newer input untouched.

All eleven period dispatcher cases and a metadata receipt-replay case passed.
They cover full finite/reset/disabled creation, explicit unlimited quota,
invalid/non-text input, reconstruction during input, stable-key editing with
sibling preservation, conflict, cancellation/menu exit, role loss, exact list
page return, Close and lost post-commit presentation. Eleven existing metadata
dispatcher cases passed during shared-input extraction. After grouping runtime
dependencies, finite period creation and formatted metadata editing passed again.
Strict typing passes across 227 source files; Ruff passes.

SQL seeding still preserves existing, empty and deleted content. The corrected
offer-card default applies to new SQL entries; existing prototype copy is not
silently rewritten when installing the candidate. A verified online schema-18
snapshot exists privately on the designated test host before first schema-19
deployment. No candidate runtime deployment or live period acceptance is claimed.

<a id="topic-6"></a>

## Dedicated Telegram acceptance

Runtime `b78be80` passed all 1,026 CI tests at 95% coverage, both required checks,
an OK Sonar quality gate and zero unresolved findings before dedicated deployment.
Deployment left the test panel process and binary unchanged and had zero
automatic restarts. The actual schema-18 → 19 upgrade preserved all previously
stored copy, catalog, periods, FAQ and support records from the online snapshot.
Only the recognized old prototype offer-card default was subsequently revised
explicitly through a conditional content update for the test rehearsal; normal
installation did not overwrite stored content.

Actual Telegram Desktop actions opened the existing hidden draft and its period
directory. A new period's duration prompt and input identity survived a real
service restart before text capture. Duration, fractional RUB price, finite
quota, reset interval and disabled availability were then staged. Verification
confirmed that no period existed before Save. Explicit confirmation created
one stable period and completed input, with the original list as its parent.

Editing that same period changed its duration, selected unlimited quota and
enabled availability. The stored row remained unchanged before confirmation.
Save retained the period key, incremented its revision, cleared automatic reset
and its interval, and preserved the price. A second real restart retained the
saved conditions; Back restored the exact period directory page and cursor with
a completed screen-presentation receipt. Both restarts had zero automatic
restarts. Existing catalog metadata, periods, copy, FAQ, support and customer
identity remained preserved. One synthetic hidden period is retained for later
catalog checks.

This verifies the administrative draft-period flow. Multi-page return,
concurrent/repeated confirmations, conflict, role loss and unknown presentation
outcomes have local dispatcher/domain evidence. Mobile, independent-account
and larger-text acceptance remain open. No production or panel operation was
performed. Every final PR revision still requires its own CI/Sonar results.
