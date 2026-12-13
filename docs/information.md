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
to 64 UTF-16 units. URLs are limited to 2,048 characters and use the same validated
HTTP, HTTPS or Telegram button destinations as FAQ. Credentials, whitespace and
invalid ports are rejected. Destinations are never fetched; private addresses in
administrator-created links are not an SSRF capability. This validation does not
assert that a document exists, is legally sufficient or meets provider policy.
Representations omit labels and destinations.

## Delivery state

This PR supplies the domain and direct schema-21 upgrade boundary only. It does
not expose an information button, edit public contacts, change the reply menu or
claim live Telegram acceptance. The adapter must check current flags on entry,
old callbacks, pagination and feedback transitions, with an explicit unavailable
state after withdrawal. The public menu remains hidden until that adapter exists
and an administrator explicitly enables the section.
