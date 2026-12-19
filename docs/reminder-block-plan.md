# Expiry-reminder delivery block

[English](reminder-block-plan.md) | [Русский](reminder-block-plan.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Scope and delivery](#topic-1)
1. [Required implementation](#topic-2)
1. [Constraints and acceptance](#topic-3)
<!-- /contents -->

> Historical plan before migration 44. See [the assembled implementation](expiry-reminders.md) for subsequent delivery and acceptance.

<a id="topic-1"></a>

## Scope and delivery

Complete the agreed F28 behavior as one functional block: shared policy, current
queue, eleven editable notices, confirmed manual check/send, the automatic pass,
sent/error history and statistics. Reuse the current implementations. Small
commits and directly affected local checks precede full Actions/Sonar on the
assembled candidate and combined actual Telegram/stand acceptance. Individual
helpers do not receive separate full deployments or live rehearsals.

The read-only queues and policy editor already have recorded live acceptance.
The template/editor candidate has focused coverage and an existing CI run; do
not redeploy it separately merely to repeat those accepted boundaries. No new
panel endpoint is needed for the observed native reads used by this block.

<a id="topic-2"></a>

## Required implementation

1. Keep one current recipient observation, policy and the stable expiry/stage
   identity. Existing manual commercial markers are equal to paid access; only
   genuine new grants are trials. Preserve the paid-right suppression rule.
2. Keep template input, preview and notice formatting on the same renderer and
   SQL content registry. Frozen outgoing requests must retain native entities,
   full names and a remaining duration derived from their observation.
3. Before enabling delivery, fix the shared runner's proven pre-send release.
   Its current claim consumes an attempt before the second eligibility read.
   An exception there must not exhaust API attempts without calling Telegram.
   Release only the exact owned lease; never overwrite another claim, a known
   result or an uncertain send. Actual API interruption retains ambiguity.
4. Admit work atomically in bot storage through the existing delivery store.
   Manual and scheduled passes use one path. A cycle/stage identity cannot be
   reopened after a confirmed, ambiguous, partial or claimed send. Replacement
   generations require affirmative unsent evidence, not absence of a success
   flag. Derive delivery outcomes from shared receipts rather than a parallel
   mutable sent/failed registry.
5. Recheck current owner, expiry, stage, switches, genuine grant and paid-right
   suppression before transmission. Native-read failure defers unsent work;
   stale or revoked work must not be sent from a cached queue. Preserve known
   rate-limit delays and attempt budgets when refreshing an unsent payload.
6. Reuse common known-message binding and fixed-target control delivery. The
   support notice flow already sends first and installs bound controls only
   after a verified receipt. Extract genuinely common operations; do not copy
   its ticket-specific state machine into reminders. Customer actions recheck
   ownership and current feature availability. Unsupported purchase/renewal
   callbacks must not be fabricated while their real routes are incomplete.
7. Record manual/scheduled runs and derive sent/error histories and statistics
   from the same admission and receipt facts. An unavailable observation is an
   error, not a successful zero count. Manual check/send requires explicit
   confirmation; refresh remains read-only. Repeated confirmation cannot launch
   another run or reopen delivery history.
8. Give the worker explicit startup/shutdown ownership and enforce the existing
   allowed-test-actor policy on every background recipient. The current test
   runtime is restricted to administrators and explicitly configured test users;
   native owner metadata alone does not authorize contacting other accounts.

<a id="topic-3"></a>

## Constraints and acceptance

Applied bot migrations 1–43 remain immutable. Add bot storage only when an
implemented block responsibility needs it. Never add panel storage, enrollment,
enforcement, reset behavior or infrastructure management.

Native API reads and Telegram sends cannot form one transaction. Revalidation
does not provide an atomic guarantee against a native mutation immediately
after the final read. State this limitation explicitly; do not claim stronger
guarantees or compensate with unauthorized panel changes. Missing native API
capabilities require a verified source inventory and a minimal exposure PR only
when necessary.

Focused checks cover preflight release/CAS, manual/automatic races, invalidated
unsent work, renewal/owner changes, policy/template changes, rate limits, unknown
outcomes, restart, exact source return and preserved previous data. Final combined
acceptance uses the checked block and dedicated bot/panel, with original test
configuration restored. Complete commercial CTA acceptance still depends on the
real purchase/renewal routes. Legacy reminder history preservation/reconciliation
belongs to F32 and remains mandatory before production cutover. Neither code nor
green checks alone establish complete F28 or whole-bot readiness.
