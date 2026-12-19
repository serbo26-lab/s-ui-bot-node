# Customer identity and directory

[English](customer-identity.md) | [Русский](customer-identity.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Migration and verification](#topic-1)
1. [Runtime observation](#topic-2)
1. [Live collection rehearsal](#topic-3)
<!-- /contents -->

The bot has one customer registry. A positive signed-64-bit Telegram user ID
identifies an account. Each row also has an immutable random `customer_ref`
for internal references. Native panel ownership is checked through TGID and recognized commercial markers. Usernames, names and language are attributes,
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

The [shared administrative profile](customer-profile.md) now reads this same
registry from support entry points. Viewing a historical ticket owner never
creates an identity or panel binding. The administrative directory uses
this registry for known users and separate native observations for access.

<a id="topic-1"></a>

## Migration and verification

Migration 1 and its checksum are unchanged. Migration 2 adds the registry and
activity/username indexes. The runner checks that installed migrations form
the exact known prefix, then applies pending statements and their checksums
in one transaction. Future versions, gaps and modified migrations are refused.

Behavior tests exercise concurrent registration, reordered observations,
username appearance/change/removal/reuse, exact-ID lookup, unknown historical
registration, tied activity pagination, invalid input and a concurrent v1
upgrade preserving formatted, empty and deleted content. The Telegram
runtime collects identities as described below. Historical imports have a
separate [review and activation process](migration.md).

<a id="topic-2"></a>

## Runtime observation

`CustomerMiddleware` is attached to message and callback intake before feature
handlers. It uses one shared `private_actor` boundary: an actual human actor,
an accessible private message and a chat ID equal to that actor's TGID are
required. Callback identity comes from `CallbackQuery.from_user`, never the
bot-authored message. Bot actors, groups, inline/inaccessible messages and
foreign private-chat contexts are ignored.

The composition root supplies the intake policy. The dedicated prototype
admits configured administrators and explicit ordinary participants in
`telegram.test_users`. Only `telegram.administrators` grants administrative
rights. Public intake is available through the separate service entry point.
The registry records observations. Protected actions independently enforce
ownership and role checks. Payment processing requires financial verification
even for a known customer.

An accepted actor is projected into the existing registry with its current
username, names and language. The observation time is the aware UTC time at
application intake. It represents the observed interaction, not the creation
date of the Telegram account, an old message date or proof of historical
registration. The transaction commits before the handler receives a `customer`
dependency. No Telegram call runs inside that transaction.

The same private-actor boundary is used by existing menu, FAQ, navigation and
input handlers. It also rejects a forged mismatch between `/start`'s actor
and private chat when invoked outside router filters. The current registry
survives application composition/restart without replacing the customer
reference or first observation. Unknown historical first dates remain unknown.

<a id="topic-3"></a>

## Live collection rehearsal

Runtime head `056ca87` passed Linux CI and Sonar with zero unresolved issues
and ran only on the dedicated test host/bot. Before the rehearsal, the
administrator had no row in the new registry. A real `/admin` message created
one; the guarded verifier compared its username and names with Telegram's
current private-chat data without printing those attributes or the token.
The bot's own TGID was not registered.

After an actual service restart, the existing administrator-menu callback
advanced interaction time while preserving the original customer reference
and first observation. The service remained active with zero automatic
restarts; deployment verified that the panel process and binary were unchanged.
The local helper is
the private operational launcher `verify_customer_observation.py`; it rejects other
hosts/bot IDs/revisions and drops privileges before SQL/token access.

The live test proves collection and restart behavior, not profile completeness
or historical production import. Tests cover username changes/removal and
concurrent/reordered observations independently; the real test account's
username was not changed during rehearsal.
