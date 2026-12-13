# Public information

The information section is independent of subscriptions, FAQ, payments and panel
infrastructure. Its settings and links live in the bot database. Migration 22
creates an initially hidden section and enables its nested feedback option.
It does not seed legal URLs, contacts or document text. Migrations 1–21 retain
their existing checksums.

## Storage and concurrency

`InformationRepository` reads one bounded SQLite snapshot. Administrative reads
include disabled links; public reads reject a hidden section and expose only
enabled links. Visibility is an explicit pair of booleans. Restarting, reseeding
content or applying migrations does not reset either choice.

All changes share a collection revision and execute under `BEGIN IMMEDIATE`.
Stale revisions, missing references, movement beyond an edge and collection
overflow leave the prior state unchanged. Transaction-local operations allow a
future confirmed form to commit its input completion and saved receipt with the
change. A repository call alone is not a Telegram confirmation or replay receipt.

Up to 32 ordered links have stable opaque IDs. Labels are single-line and limited
to 64 UTF-16 units. URLs are limited to 2,048 UTF-16 units and use the same validated
HTTP, HTTPS or Telegram button destinations as FAQ. Credentials, whitespace and
invalid ports are rejected. Destinations are never fetched; private addresses in
administrator-created links are not an SSRF capability. This validation does not
assert that a document exists, is legally sufficient or meets provider policy.
Representations omit labels and destinations.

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

Menu visibility updates on the next `/menu` or `/start`. Automatic deduplicated
menu refresh remains a separate application task. The ordered link repository
is rendered, but administrative link creation/edit/removal is not connected yet.
Live acceptance and the complete information-section scenario remain pending.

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
These domain forms still need their separate Telegram list/detail adapter;
they do not expose an additional editor or alter FAQ storage.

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
