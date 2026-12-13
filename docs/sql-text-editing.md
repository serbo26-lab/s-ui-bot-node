# Confirmed SQL text editing

Status: domain candidate on `feat/sql-text-editing`; not exposed in Telegram.
Candidate migration 21 is not deployed. Applied migrations 1–19 remain immutable;
the dedicated runtime is still the accepted schema-19 revision.

## Slot and storage ownership

The existing `content` table remains the only source of published text and native
entities. `ContentRepository.snapshot()` returns the value and its SQL revision
together. Both ordinary repository updates and confirmed edits use the same
transaction-local content read/write helpers. A stale revision or deleted slot
cannot be overwritten, and seeding still preserves existing, empty or deleted
values.

SQL storage for every message does not grant editing rights to every key. An
explicit template registry defines the supported information slots. Initially
only `welcome` is registered. Button labels, financial messages and error text
are not exposed through arbitrary-key editing. Future information slots reuse
the same engine with their own declared variables and publication rules.

The initial supported variable is `{bot_name}`. It must be supplied by the bot
identity when the welcome is rendered; it is not a configured customer identity
or a fabricated value. The default welcome will include it. A literal welcome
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

## Input and confirmation

Beginning an edit checks the actual current administrative source and reads its
content snapshot inside the transaction that creates the owner-bound form. The
caller's expected content revision must match that snapshot: opening a stale
card cannot silently adopt a later administrator's text as the editing base.
An invalid, stale or missing slot rolls back replacement of any earlier input. Forms
expire within one hour and cannot outlive their navigation source.

The original content stays published during input and preview. Invalid input
retains the prompt; valid text stores all native entities and stages a preview.
Explicit empty staging is supported. Input-again and cancellation reuse the
shared `FormSessions` ordering and saved-receipt rules.

Save validates the staged value again and conditionally updates the original
content revision. The new text, entities, saved receipt, input completion and
accepted update barrier commit in one SQLite transaction. If a later receipt
write fails, the text update rolls back. Duplicate and concurrent confirmations
resolve the same saved slot instead of publishing a second revision. Saved
replay and cancellation preserve a newer feature's input.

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
Strict typing passes across 244 source files. Telegram composition, real bot-name
substitution, `/start` versus `/menu`, UI acceptance, CI and Sonar remain pending.
No live acceptance or completion-percentage credit is assigned to this domain
boundary alone.
