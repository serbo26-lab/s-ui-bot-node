# Customer identity and directory

The bot has one customer registry. A positive signed-64-bit Telegram user ID
identifies an account. Each row also has an immutable random `customer_ref`
for panel ownership bindings. Usernames, names and language are attributes,
never ownership keys. The registry does not mirror all technical panel clients.

`CustomerRepository.observe(identity, at)` receives a current Telegram User
projection and an aware observation timestamp from the application boundary.
It atomically inserts or refreshes one row under `BEGIN IMMEDIATE`. Concurrent
first messages retain one customer reference. Only the newest observation
updates mutable identity fields; an absent username clears the old value.
Earlier observations cannot move activity backwards or restore an obsolete
username. A known first observation is the earliest recorded observation.

Store timestamps as UTC integer microseconds without floating-point conversion.
Historical first-registration dates come from migration evidence. An imported
unknown first date remains null after later interactions: display an explicit
unknown state rather than the migration or bot-installation date.

The directory sorts by last interaction descending, then TGID ascending. It
uses keyset pagination with a maximum of 100 rows per page and defaults to ten.
Each page reads the matching count and rows in one read transaction. Counts
and ordering are current at that read; separate pages are not a frozen export.
Navigation must retain its search and cursor when returning from a profile.

Search accepts an exact positive TGID or an exact username with or without
`@`, case-insensitively. All matching usernames are returned through the same
pagination. Cached/reused usernames can be ambiguous, so the interface must
show every match with its TGID and must never select an owner automatically.
Malformed queries are distinct from an empty result. No name substring search
or separate username database is introduced.

The registry describes known bot users. Active access comes from the panel's
owner-filtered access projection, not from `last_seen_at`, a local traffic
comparison or a guessed client description. Payment verification must not be
gated by a later administrative bot-user restriction.

## Migration and verification

Migration 1 and its checksum are unchanged. Migration 2 adds the registry and
activity/username indexes. The runner checks that installed migrations form
the exact known prefix, then applies pending statements and their checksums
in one transaction. Future versions, gaps and modified migrations are refused.

Behavior tests exercise concurrent registration, reordered observations,
username appearance/change/removal/reuse, exact-ID lookup, unknown historical
registration, tied activity pagination, invalid input and a concurrent v1
upgrade preserving formatted, empty and deleted content. Runtime collection
and user/admin profile screens are subsequent application work; this PR does
not deploy a registry, import real users or claim those screens are complete.
