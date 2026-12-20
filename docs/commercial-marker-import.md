# Commercial marker import

[English](commercial-marker-import.md) | [Русский](commercial-marker-import.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Source](#topic-1)
1. [Apply and repeat](#topic-2)
1. [Acceptance boundary](#topic-3)
<!-- /contents -->

Existing customer access is read from the native panel API. Its owner is the
current TGID in `desc`. PLAN is an exact alias in the bot's commercial catalog.
No panel registry, customer enrollment, payment history or creation provenance
is needed. Matching manually created access is treated in the same way.

The read-only subscription browser needs the previous catalog's stable keys,
titles and historical PLAN spellings before its first read. Import these once
into the **bot database**, separately from a later complete business-data
migration. Do not copy client IDs or create bindings.

<a id="topic-1"></a>

## Source

Prepare this versioned JSON from an internally consistent, read-only snapshot of
the previous bot's effective commercial catalog and configured server code:

```json
{
  "format_version": 1,
  "server_code": "LAB",
  "offers": [
    {
      "key": "sample",
      "title": "Example commercial access",
      "aliases": ["sample_PREVIOUS"]
    }
  ]
}
```

The canonical key and `<key>_<server_code>` are included automatically. `aliases`
is optional and contains only additional known historical PLAN values. The
import never guesses ownership by stripping an arbitrary suffix. Export the
effective catalog, including hidden commercial tariffs that still have current
access. For the frozen legacy implementation, SQL custom overrides are the source. Any incomplete or inherited values require resolution against that
implementation before export. Never invent missing keys or titles.

Exclude old trial catalog entries and issuance history. The `test` and `trial`
keys are rejected. Native records with the old `TEST` marker remain excluded by
the subscription reader. Unknown source fields, invalid labels, repeated keys,
ambiguous aliases and sources larger than 1 MiB are rejected. No client
description, credential, token or payment belongs in this file.

<a id="topic-2"></a>

## Apply and repeat

Initialize the new bot database using its normal maintenance command, then run:

```sh
sui-bot import-commercial-markers --config /etc/example-bot/config.toml \
  --source /etc/example-bot/commercial-markers.json
```

The source must be a regular file inside the validated configuration file's
directory. Resolved path checks reject parent traversal and symlinks to files
outside it. Keep this directory administrator-controlled, like the configuration
itself.

This command does not read the Telegram token, open a panel database, call an
API, run services, change the panel schema or rewrite clients. All offers and
aliases are imported under one bot SQLite transaction. New offers are drafts
without sale periods or group selections. An existing offer retains its
description, entities, price periods, state, revision and timestamps. Its title
must match the source, otherwise the entire batch fails without overwriting
administrator changes. Alias ownership conflicts also roll back the batch.

Output contains only created/existing offer counts. An unchanged retry after
completion or process restart makes no additional changes. An interrupted
transaction rolls back. Retry the same source. Archive that source privately
with the migration evidence. A changed catalog requires an explicit reviewed
source, not an overwrite switch or per-client registration.

<a id="topic-3"></a>

## Acceptance boundary

This command supplies labels for subscription reads. It does **not** migrate
periods, payment history, pending operations, balances, support, trial eligibility
or publication state. It does not publish tariffs or authorize payment writes.
Those remain separate migration and application scenarios.

The local scenarios cover idempotent and concurrent retries, interrupted batch
rollback, source and destination collisions, existing commercial settings and
recognition without customer/payment rows. Actual Telegram and unchanged-copy
panel acceptance are recorded separately. These tests do not replace them.
