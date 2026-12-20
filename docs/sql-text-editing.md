# Confirmed SQL text editing

[English](sql-text-editing.md) | [Русский](sql-text-editing.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Slot and storage ownership](#topic-1)
1. [Input and confirmation](#topic-2)
1. [Verification](#topic-3)
1. [Telegram welcome adapter](#topic-4)
1. [Live acceptance](#topic-5)
1. [Assembled interface](#topic-6)
1. [Subscription values in a draft](#topic-7)
<!-- /contents -->

> Historical evidence through PR #45 precedes the assembled interface below. Earlier percentages are retired. For current controls see [menus and texts](texts.md) and [acceptance](acceptance.md).

The domain merged in PR #44 and the Telegram adapter PR #45 has live acceptance on
runtime `77f693d`. Migrations 20 and 21 were deployed after a verified online
schema-19 snapshot; applied migrations 1–21 are immutable. Final documentation
head `3473268` passed the same 1,149 CI tests at 94% coverage, both required
checks, an OK Sonar quality gate and zero unresolved findings. PR #45 merged at
`216e5d5`.

<a id="topic-1"></a>

## Slot and storage ownership

The existing `content` table remains the only source of published text and native
entities. `ContentRepository.snapshot()` returns the value and its SQL revision
together. Both ordinary repository updates and confirmed edits use the same
transaction-local content read/write helpers. A stale revision or deleted slot
cannot be overwritten, and seeding still preserves existing, empty or deleted
values.

SQL storage for every message does not grant editing rights to every key. An
explicit template registry defines the supported information slots. Initially
`welcome` was registered. The information adapter also declares `information.body`
and `information.feedback.body`, using the same bot-name provider and native
entity handling. The registry explicitly selects each slot's editor-copy namespace.
Button labels, unregistered financial messages and error text
are not exposed through arbitrary-key editing. Future information slots reuse
the same engine with their own declared variables and publication rules.

The initial supported variable is `{bot_name}`. It must be supplied by the bot
identity when the welcome is rendered; it is not a configured customer identity
or a fabricated value. The stock welcome includes it. A literal welcome
without variables and an explicitly empty welcome are valid administrator
choices. The editor validates only declared variables and rejects a native
entity boundary that splits a variable. It does not interpret Markdown or HTML.

Templates have a 32,768 UTF-16-unit editing bound. Rendering, preview pagination
and actual message splitting belong to the Telegram adapter. Existing imported
text is retained even if it contains historical variables outside the current
registry, so it can be inspected and repaired. This is not a declaration that
legacy `{locations}` or `{support}` already has a runtime data provider. Their
migration and rendering must be resolved before cutover, without stripping the
stored original or guessing values.

<a id="topic-2"></a>

## Input and confirmation

Beginning an edit checks the actual current administrative source and reads its
content snapshot inside the transaction that creates the owner-bound form. The
caller's expected content revision must match that snapshot: opening a stale
card cannot silently adopt a later administrator's text as the editing base.
An invalid, stale or missing slot rolls back replacement of any earlier input. Forms
expire within one hour and cannot outlive their navigation source.

The original content stays published during input and preview. Invalid input
retains the prompt; valid text stores all native entities and stages a preview.
Explicit empty staging is supported where the registered slot permits it.
Reminder notices require nonempty input; existing empty SQL values are still
preserved. Input-again and cancellation reuse the
shared `FormSessions` ordering and saved-receipt rules.

Feature-owned reminder templates use this same editor with their declared
variables and preview renderer. Their chooser preserves the selected kind on
return without adding duplicate global-directory entries. Input validation and
result preview share the registered renderer, while unavailable preview facts
leave the stored template intact. Contextual validation help follows the slot's
copy namespace. See [reminder rendering](reminder-rendering.md).

Save validates the staged value again and conditionally updates the original
content revision. The new text, entities, saved receipt, input completion and
accepted update barrier commit in one SQLite transaction. If a later receipt
write fails, the text update rolls back. Duplicate and concurrent confirmations
resolve the same saved slot instead of publishing a second revision. Saved
replay and cancellation preserve a newer feature's input.

<a id="topic-3"></a>

## Verification

The initial domain/schema-20-upgrade/content/customer/WAL set passed 59 cases.
The expanded edit and upgrade set passed 27 cases, including real stored source
binding, forged administrative flags and the existing catalog upgrades. They use
synthetic text, identities and native SQLite. The schema-20 upgrade case retains
a pending group confirmation and existing formatted welcome.
The final combined edit/upgrade/content/customer/WAL set passed 67 cases after
adding the expected-card-revision guard. Source, staged content and receipt
projections are read through the caller's transaction; no expiry sentinel or
separate write connection is used.
Strict typing passes across 244 source files. At this point Telegram composition, real bot-name substitution, `/start` versus `/menu`, UI acceptance, CI and Sonar were pending.
PR #44 final head `e8306d7` passed all 1,135 Linux CI tests at 94% coverage, both
required checks, an OK Sonar quality gate and zero unresolved findings. It merged
at `bf4eab4`. No live acceptance or completion-percentage credit is assigned to
this domain boundary alone.

<a id="topic-4"></a>

## Telegram welcome adapter

The candidate adds **Texts and appearance → Welcome** under the existing
administrative home. Current text, edit input, native result review and raw
template view share one SQL form. Long text uses bounded pages; Cancel and Save
restore the actual slot source, retaining its page/mode and administrative parent.
Confirmation uses the content revision displayed in the original slot card.

`{bot_name}` is resolved through the SDK's cached `getMe` identity. Startup checks
that identity before polling and warms the same cache used by the template
renderer. It is the bot's display name, not the current user's name. No token or
customer-specific value enters the template model. Native entity offsets are
adjusted by the common renderer. The rendered result also has a 32,768 UTF-16-unit
bound, so repeated variables cannot expand a valid-sized template into an
unbounded message sequence.

Each `/start` renders the current published SQL welcome and supplies the reply
keyboard. `/menu` supplies the current keyboard with the short SQL menu prompt
and does not repeat the welcome or create another inline menu card. Both commands
end unsaved input through the existing input middleware. An empty welcome uses
the SQL menu prompt. An unresolved historical template also leaves navigation
available using that prompt; its stored text is retained and the admin slot
shows an explicit original-template diagnostic. No raw template enters logs.

The prompt's review control can recover a captured preview after a lost display
acknowledgement. Viewing a preview records update ordering without editing its
text. Saved non-Save controls resolve the same receipt and preserve newer input.
The editor uses the shared text-capture lifecycle, administrative screen guard,
form parameters, SQL buttons and text paging; catalog controls retain their old
SQL label keys.

The initial welcome/prototype/runtime set passed 35 cases. The expanded welcome
and existing metadata/period/group dispatcher set passed 57 cases. Ruff and
strict typing pass across 255 source files. These local checks still required full CI, Sonar, a schema-19 upgrade deployment and actual Telegram and restart acceptance before the adapter could receive completion credit.

<a id="topic-5"></a>

## Live acceptance

Runtime `77f693d` passed all 1,149 Linux CI tests at 94% coverage, both required
checks, an OK Sonar quality gate and zero unresolved findings before dedicated
deployment. The online snapshot passed integrity verification and used DELETE
journaling after both backup connections were closed. Direct schema 19 → 21
upgrade retained every old SQL copy value, catalog offer/period, FAQ/support row
and stable customer identity. No earlier rehearsal was reseeded. The test panel
process and binary remained unchanged.

Actual Telegram Desktop actions opened the registered welcome slot and its
input. A real service restart retained the exact prompt, form and input context.
A synthetic template sent with Telegram bold formatting produced the expected
rendered bot name. Result/template switching retained the native formatting;
published SQL stayed unchanged until the actual Save action. Save published one
new content revision, completed input and retained the durable receipt and
original slot parent. A second real restart retained the same saved result.

Two actual `/start` commands displayed the formatted welcome. The intervening
`/menu` showed only the short SQL prompt and reply keyboard, without a repeated
greeting or an inline main-menu card. The prior welcome and its entities were
restored using an expected-revision update. Back returned to the original text
directory with a completed screen receipt. Final checks found no active input
and preserved the old copy, catalog, FAQ, support and identity records. Both real
restarts had zero automatic restarts. Production was not accessed.

At that revision the welcome/edit/command scenario added one support/content/administration point, bringing the former verified progress measure to 62%. Mobile, independent-account and enlarged-text acceptance were separate work. The group API, publication, commercial operations and the remaining goal were still open. This evidence does not establish production readiness.

<a id="topic-6"></a>

## Assembled interface

Admin → Interface and texts → Section texts groups 19 additional SQL slots.
Purchase covers tariff selection, no available tariffs and choosing terms.
Subscriptions covers the empty state and current card. Profile covers identity
and referrals. Support covers topic and first message. Results covers paid,
applied, closed, manual, free, fully refunded, refunded before service, expired paid and free changes and dismissed invoices. Welcome, Information,
trial description, proxy and reminder templates keep their own editors.

These additional slots require a nonempty value. Keep each listed factual
placeholder exactly once. Native formatting survives confirmation. Variables
in previews use explicitly labelled example data. The live reader substitutes
its own facts and performs its usual authorization checks. Editing changes
neither amounts nor access. System errors, callback names and button commands
remain outside this editing surface.

<a id="topic-7"></a>

## Subscription values in a draft

Open **Интерфейс и тексты → Тексты разделов → Мои подписки → Карточка подписки** and inspect
the rendered example before saving. The registered slot is `access.body`.
Its `{lifetime}` field uses an automatic unit for the stock text, including
formatting-only edits. Changing the words switches it to the original numeric
GiB field. Include the intended unit once in a custom template. The preview
uses a fictional 5 MiB counter, which displays as 0,0049 in a numeric field.

The nested `{traffic}` line is rendered separately. Its SQL template
`access.traffic.finite` supplies `{used}` and `{limit}`. This inner template
is outside the Telegram slot registry. Changing the outer wording does not
change the unit policy of the inner line. For a custom inner template, include
the GiB suffixes yourself. The sample uses a 1 GiB limit and honors stored
custom examples. Template mode still shows the original placeholders.
Preview does not publish edits or inspect any customer.
