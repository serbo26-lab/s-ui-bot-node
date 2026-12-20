# Reminder template rendering component

[English](reminder-rendering.md) | [Русский](reminder-rendering.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

This independent component defines the eleven agreed type/stage slots and their
shared variables: `subscription_name`, `tariff`, `expires_at`, `remaining` and
`bot_name`. The paid-access informational variant is valid only for trial expiry.
The feature-owned chooser registers these slots with the existing SQL text editor;
it does not enqueue work, send messages or edit access.

Preview and [delivery](expiry-reminders.md) use one native rich-text renderer. Full names and
entity offsets are preserved; expiry uses the existing SQL date/time formatting.
Remaining duration uses the supplied observation. Days include whole hours,
shorter periods show whole hours and minutes, and seconds appear in the final
minute. SQL owns sample text, units and separators. Bot
name comes from the verified Telegram identity and cannot be overridden by other
values. Invalid variants, unknown variables, unrenderable expiry and formatting
boundaries inside variables are rejected.

Focused component cases passed for all slots, observed durations, subsecond
boundaries, native entities, SQL edits and read-only previews. Latest-head CI and
complete shared editor/interface acceptance remain required before release. This
component does not establish complete F28 acceptance.

## Shared editor candidate

The reminder overview opens a grouped chooser for paid and trial notices. The
eleven slots do not become eleven additional global text-directory buttons.
Selection opens the existing content form; variable validation, native entities,
preview/raw pages, staged values, expected revisions and saved receipts remain
shared. Input and preview use the same registered renderer. A missing preview
observation is explicit and retains the original template; a later result refresh
can recover without reseeding content.

Back restores the selected reminder type and the exact message source. Existing
welcome, information and trial slots retain their variable contracts and receive
their own validation help. Reminder inputs require nonempty text; switching a
reminder off belongs to its policy controls. Previously stored empty/deleted
values are retained and never recreated by browsing or normal seeding.

No schema change is required: existing content, edit forms and navigation supply
all state. Focused dispatcher checks cover every slot, grouped navigation,
formatted variable input, confirmation after restart, replay, cancellation,
invalid input, current SQL data, preview failure/recovery and role rejection.
Latest-head Actions/Sonar and actual dedicated-bot acceptance remain required.
