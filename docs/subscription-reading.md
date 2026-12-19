# Catalog-backed paid subscription cards

[English](subscription-reading.md) | [Русский](subscription-reading.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Commercial recognition](#topic-1)
1. [Current identity and read consistency](#topic-2)
1. [Display semantics](#topic-3)
<!-- /contents -->

This component reads existing paid access. It changes no panel client, creates
no invoice and grants no access. URL delivery, native IP statistics, new trials and commercial actions have separate [acceptance boundaries](acceptance.md).

<a id="topic-1"></a>

## Commercial recognition

Bot migration 36 stores exact PLAN-to-offer aliases in the bot database. Existing
offers receive their canonical key as a marker; new offers receive it in the same
SQL transaction through a bot-only trigger. Historical spellings can be imported
idempotently without moving an existing marker to another offer. Alias collision
rejects the transaction instead of silently reclassifying existing access.
Tariff visibility does not remove markers for existing access. Current titles
come from the same SQL catalog, not copied panel metadata or hardcoded defaults.

There is no per-client registry, origin classification or payment-history gate.
Manually created native clients with valid TGID and a recognized PLAN participate
equally. Missing, malformed, contradictory or unmatched descriptions are excluded.
Old TEST cards and trial issuance history are not imported. Recognition creates
neither customer rows, payment receipts nor referral qualifications.

<a id="topic-2"></a>

## Current identity and read consistency

The service validates the numeric Telegram actor, reads the catalog, lists native
clients and re-reads the exact selected full card. Current desc authorizes that
detail; an old Telegram view or prior list is insufficient. A stale explicit ID
never selects a different client's card. A list/detail disagreement or catalog
change during I/O requires a fresh observation. No local write transaction spans
a panel request. These checks do not claim a cross-system atomic snapshot.

The same native adapter, current-owner reader, SQL content renderer and durable
navigation are reused. First entry opens the first owned card in native ID order.
Arrows update that message and display its position among all owned accesses.
A single card has no arrows. Refresh and restart retain the exact client ID and
recheck authorization. Callback data carries opaque navigation tokens, never
names, desc or credentials. Long Unicode names remain complete through shared
UTF-16 text pagination and SQL entities remain intact.

<a id="topic-3"></a>

## Display semantics

Expired positive expiry takes priority over enable. Otherwise enable=false is
displayed as disabled; enabled unexpired/unlimited access is active. Delayed
start is explicit. Traffic volume is not used to invent an access-expiry cause.
Native timestamps are Unix seconds. Zero expiry is unlimited; an unrepresentable
date is unknown rather than a guessed date.

Finite traffic shows current Up+Down and quota with a bounded text bar. Unlimited
traffic shows neither a numerical limit nor a usage bar. Lifetime traffic is
TotalUp+TotalDown+Up+Down: native reset moves current counters to totals, so the
sum remains unchanged. Usage uses compact labels. The finite limit follows
the byte-preserving [period display](catalog-periods.md). Custom numeric
templates keep GiB fields and provide their own unit suffixes.
This is the native counter projection, not an independent collection system.

The assembled candidate connects [native URLs and reveal/copy](subscription-links.md),
finite-quota reset information and observed IP policy. An unavailable observation
leaves the active count unknown. A disabled module and an observed zero are
distinct states. Renewal and tariff changes use [current access checks](existing-access.md).
Purchase and trial conversion have their own [payment and service evidence](paid-order-lifecycle.md).

The dedicated prototype allows administrators and ordinary users explicitly
listed in `telegram.test_users`. Ordinary users have access only to their own
cards. Use isolated test services and verify real client behavior separately.
