# Reminder template rendering component

This independent component defines the eleven agreed type/stage slots and their
shared variables: `subscription_name`, `tariff`, `expires_at`, `remaining` and
`bot_name`. The paid-access informational variant is valid only for trial expiry.
It does not register editor entries, enqueue work, send messages or edit access.

Preview and future delivery use one native rich-text renderer. Full names and
entity offsets are preserved; expiry uses the existing SQL date/time formatting.
Remaining duration is derived from the supplied observation, including seconds,
rather than a fixed stage label. SQL owns sample text, units and separators. Bot
name comes from the verified Telegram identity and cannot be overridden by other
values. Invalid variants, unknown variables, unrenderable expiry and formatting
boundaries inside variables are rejected.

Focused component cases passed for all slots, observed durations, subsecond
boundaries, native entities, SQL edits and read-only previews. Latest-head CI and
complete shared editor/interface acceptance remain required before release. This
component does not establish complete F28 acceptance.
