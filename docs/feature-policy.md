# Menu and action policy

[English](feature-policy.md) | [Русский](feature-policy.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Scope of a disabled control](#topic-1)
1. [Revision and persistence](#topic-2)
1. [Delivery state](#topic-3)
1. [Administrative adapter](#topic-4)
1. [Keyboard and entry checks](#topic-5)
1. [Test-bot acceptance](#topic-6)
<!-- /contents -->

The feature policy defines eight ordered user-menu entries and two independent
new-action controls: renewal and tariff change. Administrator access is defined
only by the configured numeric identities and has no visibility switch. A policy
value grants no user role, subscription ownership or payment authorization.

Migration 24 stores nine initially enabled controls. Information uses its existing
`information_settings.enabled` value and preserves the independently configured
feedback option. It never has a second row in the new flags table. Trial and proxy features use this same policy.
They have no duplicate switches.

<a id="topic-1"></a>

## Scope of a disabled control

For subscriptions, profile, support and FAQ, disabling the root entry hides that
entry and rejects obsolete root-menu requests. Existing explicit contextual
routes remain available after their normal ownership/state checks. Examples are
an existing ticket opened from its notice, a subscription opened from its reminder
and an assigned instruction opened from its subscription.

Trial, purchase, renewal and tariff change controls govern starting new actions.
Proxy and information controls govern access to their complete sections. An old
or contextual entry does not override those disabled controls. Turning off
purchase does not turn off renewal or tariff change. None of these configuration
changes cancels existing invoices, removes access, suppresses confirmed-payment
processing or deletes history. Application code must enforce the policy at each
actual entry/order boundary without using it to reject existing obligations.

<a id="topic-2"></a>

## Revision and persistence

Reads use a single SQLite snapshot. The expected revision includes both the local
policy revision and the existing information collection revision. Changes through
either administrative information controls or the unified menu card
invalidate a stale policy preview. Feedback is read from its current source when
changing information visibility and is never reverted by an old menu proposal.
This conservative revision also invalidates a preview after information-link edits.

Explicit boolean writes run under `BEGIN IMMEDIATE`; no-op targets do not advance
the revision. Missing configuration fails closed instead of restoring defaults at
read time. Transaction-local operations allow a future confirmed form to commit
its receipt atomically with the flag change. Restart and migration preserve every
explicit choice. No policy read or write calls Telegram, the panel or a payment
provider.

<a id="topic-3"></a>

## Delivery state

Domain PR #52 final head `925f292` passed 1,332 Linux CI tests at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `1624acb`. Migration 24 has since been deployed with the accepted
administrative adapter. Applied migrations 1–24 remain immutable.

The following adapter supplies a unified administrative card, collapsible reply keyboard
rendering and checks for known root entries. Event and periodic keyboard refresh and deduplicated delivery followed separately. Existing information behavior
continues to use its original switch. These checks alone did not verify new orders, proxies or trials. Commercial and technical flows also require panel capabilities and order-boundary policy checks.

<a id="topic-4"></a>

## Administrative adapter

The administrative home opens one card containing the eight root entries and the
two independent actions in fixed order. Selecting a control shows its explicit
target and scope explanation. Confirmation compares the stored revision pair;
duplicate old callbacks cannot reverse the saved target. Returning restores the
same policy card and its actual administrative parent.

These are ordinary configuration writes. A publication failure after the SQL
change leaves the saved choice intact; another attempt with the stale revision
reports a conflict rather than toggling again. Reopening reads the current state.
They do not use or pretend to be commercial entitlement receipts. Preview sends
only the requesting administrator's current keyboard and a short SQL prompt,
without starting a trial or order.

The information card and menu card operate on the same underlying switch.
Changing feedback through information settings invalidates a stale menu preview;
changing information visibility through the menu preserves the actual feedback
choice. Administrator controls stay available to configured identities even when
every user entry is hidden.

<a id="topic-5"></a>

## Keyboard and entry checks

`MenuKeyboard` renders the canonical order from one policy snapshot. The enabled
trial occupies its own first row; all remaining entries use two columns. An
administrator button comes only from the configured role predicate. An ordinary
user with no visible entries receives `ReplyKeyboardRemove` and an SQL empty-state
prompt instead of an invalid empty keyboard or an invented administrative entry.
Trial eligibility also requires [customer and panel checks](new-trials.md). The renderer alone proves no trial entitlement.

The message middleware recognizes current SQL root labels and supported direct
root commands. Shared input-exit handling precedes it, so a hidden stale menu
label cannot become a ticket answer or an administrative text edit. The known
prototype purchase CTA is also checked after purchase visibility changes. This
is a synthetic interface check, not verification of a commercial order engine.
Order creation must check its action flag in the order transaction.

Bound feature navigation is not classified as a new root request. Existing FAQ
browsing and ticket cards retain their feature authorization and state checks.
Information keeps its own complete-section withdrawal/unavailable-card behavior.
Unknown callbacks and existing financial obligations are not reclassified by a
text pattern. Missing policy fails closed for user root entries while preserving
configured administrator access for repair.

Menu labels use a bounded, parameterized `ContentRepository.get_many()` snapshot.
It preserves requested order, duplicate keys, native entities and explicit empty
values; deleted or missing keys fail rather than reappearing from defaults. The
same operation supplies prototype copy batches and input-exit labels, avoiding
one database connection per label on every message.

The initial menu/information/welcome/prototype adapter set passed 78 local cases.
After adding the empty-customer-menu state, 49 runtime, FAQ-input and existing
support-workflow cases passed. Adapter PR #53 final head `bb4a982` passed all
1,369 Linux CI cases at 94% coverage, both required checks and an OK Sonar quality
gate with zero unresolved issues. It merged at `73d5369`.

Menu assembly and protected route registration belong to `prototype.menu`.
The main composition root delegates to its named keyboard, administrative and
guard components instead of growing another route-registration branch. After
that extraction, all 37 focused menu-administration and root-runtime cases passed;
Ruff and strict mypy passed across 287 source files.

<a id="topic-6"></a>

## Test-bot acceptance

The exact `bb4a982` runtime was installed on the dedicated test bot after a
protected online SQLite snapshot. Its direct schema-23 upgrade retained previous
copy, FAQ, catalog, support and customer identity data. The test panel process and
binary were unchanged.

Actual Telegram Desktop actions opened the unified card, prepared trial
disablement and retained the unsaved confirmation through a real service restart.
The first selection made no configuration write. Confirming changed the target
and returned to the settings card. Keyboard preview omitted the trial entry;
submitting its obsolete label received the current unavailable notice and keyboard.
Further confirmed actions restored the original flags and returned to the original
administrative home. No pending input or test configuration remained.

Receipt PR #54 adds a rendered-keyboard intent backed by the existing Telegram
delivery ledger; see [menu-refresh.md](menu-refresh.md). The following adapter
wires it into explicit commands, completed interactions and bounded periodic
work. Its `558a242` runtime passed CI/Sonar and dedicated Desktop/restart/form
deferral acceptance, recorded in the [menu refresh guide](menu-refresh.md). Menu acceptance does not prove
a real trial, invoice, renewal or entitlement command.
