# SQL copy upgrade and rollback

[English](stock-upgrade.md) | [Русский](stock-upgrade.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Decision record](#topic-1)
1. [Rollback](#topic-2)
1. [Unit labels and history controls](#topic-3)
<!-- /contents -->

Use the wheel and lock from the same commit. Stop all writers and retain a tested
SQLite backup, the old wheel, its lock and its settings. Use SQLite's backup API
or a consistent offline snapshot that includes committed WAL data. Rehearse on an
isolated copy before upgrading the service. No Telegram polling or provider
requests are needed for this operation.

```sh
sui-bot sync-content --config FILE
sui-bot sync-content --config FILE
```

This command **writes** changes. It performs the same migration, activation
check, copy synchronization and monitoring initialization as `initialize`,
and prints the copy decisions as JSON. It cannot activate a staged legacy
database. No command in this procedure changes the panel. Keep the report
private. Use the existing SQL-backed text editor to review its supported slots.

Use the text editor or its versioned update operation for individual SQL edits.
The low-level `ContentRepository.seed` helper builds original stock fixtures.
It creates revision-one rows without custom file provenance. An exact historic
default written through that helper is eligible for a later stock upgrade.

<a id="topic-1"></a>

## Decision record

Migration 64 adds `content_defaults`. Migration 65 retains private chat and
media-group keys for rejected support albums so that later parts cannot enter
another form. Migration 66 adds `content_custom_sources`. It stores a resource
digest for each nonstandard file override, including newly inserted slots.
Migration 67 retains all distinct digests per slot, including existing entries
from migration 66. All preceding migration checksums remain unchanged.

A later switch to the distributed file preserves these slots even when their
contents match a historical stock value. The review list includes configured
overrides independently of the insert or preservation counts. Every recorded digest for that slot must be verified
as a distributed bundle before the provenance restriction clears. The remaining revision and formatting checks still apply.
Keep the configured file during the first upgrade so the synchronizer can
observe old file overrides. For deployments that have already lost the
original file, compare old manual overrides with a backup before upgrading.

The packaged resource provides the current defaults. An exact older distributed
file is recognized by its whole-file SHA-256. A custom file can seed missing
keys. A difference from stock in an existing configured slot is preserved for
review. Install the matching stock file with the new wheel and keep an explicit
record of any operator overrides.

| Decision | Handling |
| --- | --- |
| added | Insert an absent key at revision 1. Stamp it only if it matches stock. |
| unchanged | Keep matching text and native entities, including their attributes. |
| updated | Replace a proven old stock value, increment its revision and stamp the new digest in the same writer transaction. |
| edited | Keep a revision changed by an operator, including a deliberate edit back to a known stock value. |
| deleted, empty | Preserve tombstones, empty texts and whitespace. |
| draft | Preserve the slot under an active input or preview. Check after save or cancellation. |
| review | Preserve an import with uncertain origin, an unrecognized value, an override or malformed formatting. |
| unmanaged | Preserve a key outside the active resources. |

The review list contains stock keys and SHA-256 digests of other UTF-8 key names.
It contains no field text. Match an unknown key locally with
`hashlib.sha256(key.encode()).hexdigest()`. Check a preserved value and its
native formatting against the intended template variables before changing it.
A repeat on unchanged data must have zero additions and updates.

An unstamped upgrade needs revision 1, an exact historical text and entity
fingerprint for that key, and no import checkpoint. A managed upgrade needs
both the stored revision and digest. An out-of-band edit that sets every field
and the revision back to a known historical value is indistinguishable from
the original. Use the editor for future changes. The historical ledger is
reproducible with `python scripts/content_history.py` from a full checkout.
Its fixed predecessor must remain available when regenerating it.

<a id="topic-2"></a>

## Rollback

Stop the new process before restoring. Revert database, wheel, dependency
environment and settings together. Verify database integrity, foreign keys,
content revisions and outstanding orders. Reconcile intervening operator,
payment and delivery events before restarting any workers. Never remove migration
rows to force the old code to accept a newer database. Keep one polling owner.
See [support input](support-input.md) and [operating procedure](service.md).

<a id="topic-3"></a>

## Unit labels and history controls

The historical digest list also covers the exact distributed resource from
`ebc957c2`. Before switching, preserve the current file, database and wheel.
Rehearse synchronization twice. Compare all custom rows, serialized entities,
tombstones, empty slots, custom source records and open edits. The second pass
must have no new additions or updates. A database upgraded with the new stock
texts must be restored with its matching wheel when rolling back.

The stock subscription, quota and trial templates accept complete size labels
in binary units. Their four unit patterns are stored in SQL under
`traffic.unit.*`. Custom template text retains the original numeric GiB
variables, including the precision used by the period editor. Keep explicit
unit suffixes when customizing these numeric fields. The renderer reads and
fills the same SQL revision. Formatting-only changes retain adaptive labels.
For finite access, durations show days with hours, hours with minutes, or
minutes. Seconds appear during the last minute. Expiry evaluation and
commercial calculations always use the original timestamps and byte counters.

The subscription example includes a new SQL notice under
`texts.section.mode.traffic`. Synchronization recognizes the resource from
`614ad215`. Existing editable text, explicitly empty or deleted values and
customized examples are preserved. Review the [rendered example](sql-text-editing.md)
before saving. Verify the unit suffix for each customized numeric label.

### Customer interface upgrade

The exact resource distributed at `0209456` is recognized even if the
configured file still points to this release. The synchronizer adds missing
`ux.*` keys and updates only proven defaults. Retired support and subscription labels may
remain in the unmanaged inventory. The UI no longer reads them. Do not remove
rows during the upgrade. Check the report for custom checkout labels, ticket
headings and connection instructions. A customized file retains priority
even if individual lines resemble a previous release.
