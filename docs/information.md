# Public information

[English](information.md) | [Русский](information.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Storage and concurrency](#topic-1)
1. [Delivery state](#topic-2)
1. [Confirmed link forms](#topic-3)
1. [Link-management adapter](#topic-4)
1. [Live acceptance](#topic-5)
1. [Explicit public contacts](#topic-6)
1. [Fixed document slots](#topic-7)
<!-- /contents -->

The information section is independent of subscriptions, FAQ, payments and panel
infrastructure. Its settings and links live in the bot database. Migration 22
creates an initially hidden section and enables its nested feedback option.
It does not seed legal URLs, contacts or document text. Migrations 1–21 retain
their existing checksums.

<a id="topic-1"></a>

## Storage and concurrency

`InformationRepository` reads one bounded SQLite snapshot. Administrative reads
include disabled links; public reads reject a hidden section and expose only
enabled links. Visibility is an explicit pair of booleans. Restarting, reseeding
content or applying migrations does not reset either choice.

All changes share a collection revision and execute under `BEGIN IMMEDIATE`.
Stale revisions, missing references, movement beyond an edge and collection
overflow leave the prior state unchanged. Transaction-local operations allow a confirmed form to commit its input completion and saved receipt with the
change. A repository call alone is not a Telegram confirmation or replay receipt.

Up to 32 ordered links have stable opaque IDs. Labels are single-line and limited
to 64 UTF-16 units. URLs are limited to 2,048 UTF-16 units and use the same validated
HTTP, HTTPS or Telegram button destinations as FAQ. Credentials, whitespace and
invalid ports are rejected. Destinations are never fetched; private addresses in
administrator-created links are not an SSRF capability. This validation does not
assert that a document exists, is legally sufficient or meets provider policy.
Representations omit labels and destinations.

<a id="topic-2"></a>

## Delivery state

The domain PR supplies the direct schema-21 upgrade boundary. Its separate
Telegram adapter adds `/information`, a conditional reply-menu entry, bounded
document/text pages and feedback with contextual return. The dedicated prototype
retains its existing test-actor allowlist; it does not enable production intake.

Current flags are checked at entry, feedback transitions and page refreshes.
Withdrawal replaces the old message and its controls with an unavailable state.
URL buttons already delivered to Telegram clients cannot be retroactively revoked
by a bot callback check. Contacts are rendered only for currently available
feedback; they never come from the administrator list or customer registry.

The administrative entry offers explicit visibility previews and confirmation.
Targets contain both boolean choices and the expected SQL revision, rather than
an instruction to toggle whatever value exists later. A stale card cannot adopt
a concurrent change. The shared owner/message-bound navigation rejects duplicate
old controls; a failed publication does not roll back an already committed flag
choice. Reopen or refresh reads that saved choice. These settings are ordinary
configuration, not commercial or entitlement operations.

Both section descriptions use the existing SQL text editor, including native
entities, `{bot_name}`, empty values, conditional publication and saved receipts.
Its declared slot registry also selects editor copy; information editing does not
display welcome-specific save/clear labels. Opening a description from information
settings returns to that exact source, and the same slots remain accessible in
the common text directory. Existing welcome-specific SQL keys are preserved;
generic input guidance uses new keys and does not overwrite customized content.

Menu visibility updates on the next `/menu` or `/start`. [Automatic keyboard refresh](menu-refresh.md) is handled separately. The link-management adapter
adds administrative creation, field editing, visibility, ordering and removal
through the confirmed forms below. Runtime `b092c2a` passed CI/Sonar and dedicated
Desktop acceptance.

<a id="topic-3"></a>

## Confirmed link forms

Migration 23 adds staged owner/source-bound link forms without changing published
settings or links. Creation requires a real single-line label followed by a real
URL. There is no fabricated destination during label validation. Changes to a
label or URL accept one field and keep the other original field. Visibility,
removal and movement are review-only commands with explicit staged values.

Beginning a form checks the actual current administrative message, collection
revision, target and capacity before replacing earlier input. Forms expire within
one hour and cannot outlive their navigation source. Invalid input keeps its
current prompt. Starting creation again requires both fields again.

Confirmation uses the shared `FormSessions` ledger. The collection mutation,
revision, saved result and input completion share one transaction. Duplicate or
concurrent saves resolve the same result. A failed saved-receipt write rolls back
the link change. Another administrator's intervening change produces a conflict
and retains the staged preview. Saved replay or cancellation preserves a newer
input. The URL bound is checked during input and final value validation, so an
astral-character URL cannot pass a character count yet overflow its complete
Telegram preview. A synthetic regression reproduced that gap before correction.
The separate Telegram list/detail adapter uses these forms rather than
creating another editor or altering FAQ storage.

<a id="topic-4"></a>

## Link-management adapter

The information settings card opens an eight-row paginated list. A detail card
shows the real label, complete URL, visibility and available movement controls.
Creation asks for a label and then a URL. Editing an existing field asks only for
that field. Every mutation displays the explicit command and staged values before
confirmation; text sent during a review-only command cannot change it.

Form input uses the shared `TextFormInput`, actor locks and durable input coordinator.
Screen publication, administrator checks and callback binding reuse the existing
components. Callbacks contain opaque navigation references and short action names,
never labels or document URLs. The information feature has its own composition
module; the main dispatcher only delegates routes, input and lifecycle ownership.

After creation, the detail card returns to its source list page. Field changes and
movement return to the same detail context. Confirmed removal returns to the
original list, with its page clamped if it became empty. Restart reconstruction
retains that context. A publication failure after a committed save leaves a durable
receipt; replay resolves the same link instead of creating another one.

The initial composed browser/link set passed 29 local cases, including all mutation
types, native input, duplicate confirmations, invalid values, revoked targets,
concurrent changes, restart return and publication recovery. These tests use an
independent checkout and its imported source; they do not mutate a checkout while
its full regression run is reading files. The expanded combined link/information/FAQ set
passed 45 cases after adding complete native-size URLs, revoked administrator
access and old saved-receipt replay while a newer FAQ prompt remains active.

<a id="topic-5"></a>

## Live acceptance

Runtime `014cd10` passed 1,290 Linux CI tests at 94% coverage and both required
checks with zero unresolved Sonar findings. It was deployed to the dedicated
test bot after an online SQLite backup with successful integrity verification.
The direct schema-21-to-23 upgrade retained all previously published copy,
catalog metadata/periods/bindings, FAQ, support messages and customer identity
facts. No prior fixture or welcome rehearsal was reseeded. Applied migrations
1–23 are immutable.

Actual Telegram Desktop actions opened the information settings and its empty
link list, submitted a label, and stopped at the URL prompt. A real service
restart retained the same input, source and label. Submitting the URL produced an
unpublished preview; confirmation saved one link, its receipt and input completion.
A second real restart retained the same link and returned through its original
list to information settings.

Actual visibility confirmation enabled the section. The shared text editor then
accepted a native bold description containing `{bot_name}`, displayed the verified
bot name and published one content revision after Save. `/menu` showed the section;
its public card displayed the formatted description and confirmed document button.
Feedback showed the configured empty-contact state and retained a public return.
No external document was opened or fetched during this test.

Exact test-fixture cleanup removed only that link and restored the original empty
description and visibility with revision checks. Updating the old feedback card
replaced it with an unavailable state and removed its former controls. A subsequent
`/menu` omitted the hidden section. All pre-upgrade content and other domain data
remained unchanged; the test panel process and executable were unchanged.

The live description card exposed welcome-specific guidance. Runtime `b092c2a`
corrected the slot's copy namespace using a new SQL key, without overwriting
existing welcome/custom content. Both information-description regression cases
passed, and the complete 1,290-test CI/Sonar gate passed for that revision. The
corrected card was inspected in Desktop and its SQL publication verified after
deployment. Both test releases were active with zero automatic restarts.

This verifies the Desktop information/link scenario and adds one administrative
acceptance point. Mobile, independent-account and larger-display acceptance remain
part of the broader goal. Populated public contacts, all link mutations, collection
bounds and concurrent/error paths have composed SQLite/Telegram tests; they are
not claimed as separate live provider or multi-client acceptance. Production and
the production token were not used.

<a id="topic-6"></a>

## Explicit public contacts

Optional configuration is separate from the Telegram administrator identities:

```toml
[public_contacts]
telegram_username = "example_contact"
email = "public@example.test"
```

Omit either field when unavailable. The username omits `@`; the email is a plain
ASCII mailbox address, without display names or mail headers. This validates
syntax, not ownership or deliverability. Settings changes take effect after the
normal controlled bot restart. Contact values are not included in representations
or validation-error input. With no contacts configured, feedback displays the
SQL-backed empty state and directs access questions to the existing support entry.

<a id="topic-7"></a>

## Fixed document slots

Privacy policy and agreement are independent optional SQL URL slots in the
information editor. Use the existing editor to set, preview, confirm or clear a
plain URL. An empty value omits the corresponding button. These slots do not
replace the administrator's ordered custom links. Validation, version checks,
navigation and cancellation use the same path as the other information edits.
Existing installations start with both slots empty.
