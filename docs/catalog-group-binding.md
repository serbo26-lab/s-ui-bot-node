# Confirmed panel group binding

Status: domain implementation merged in PR #42. Migration 20 was deployed with
welcome runtime `77f693d`; applied migrations 1–21 are immutable. The
panel read API is still a proposal. Its Telegram adapter is described
separately. No publication or technical-client migration is enabled here.

## Ownership and read boundary

An offer stores one current `(panel_id, profile_id)` mapping. The panel owns
the group, exact group name, assignments and enforcement. `GroupReader`
supplies the same typed safe projections as the panel adapter; `PanelClient`
satisfies this port without a second HTTP implementation. There is no SSH,
panel database read, administrator-token fallback or copied group policy.

Before a preview, the use case verifies its real administrative navigation
source and expected draft revision. It reads capabilities and the selected
profile outside the SQL write transaction, requiring the configured panel
identity, matching profile ID, enabled selection and available location/IP
facts. Available zero locations is valid; unavailable data is not substituted
with zero or unlimited. The bound source and draft revision are checked again
inside the transaction that creates the form and replaces prior input.

Preview persists the panel facts, source, expected offer revision and form
revision. It does not change the offer's mapping. The existing public title
and rich description remain independent from the exact panel group name.
Forms expire within one hour and cannot outlive the source view. Clock reads
after network I/O ensure that elapsed time cannot bypass source/form expiry.

## Confirmation and recovery

Save reads the selected group again outside the local transaction. Its entire
projection must match the reviewed facts, including revision, exact name,
eligibility, assignments and effective IP policy. A change retains the preview
and requires a new review. A failed read cannot authorize a binding.

The local commit rechecks form/input ownership, phase and revision plus the
offer's expected revision. Mapping replacement, offer revision, saved receipt,
input completion and source-update ordering commit together. Receipt failure
after the mapping write rolls everything back. Draft rebinding replaces the
one current mapping; it neither publishes the offer nor moves panel clients.
Live-offer group changes still require their separate confirmed reconciliation
operation preserving all owned subscriptions and paid rights.

`FormSessions` supplies duplicate/concurrent-save recovery. Saved replay does
not read the panel or change the mapping again; it preserves newer input and
advances the update barrier. If concurrent validation fails after another
confirmation has already committed, only that same form's durable saved
receipt can resolve the result. Uncommitted failures retain their error.
Cancellation propagates; no arbitrary network retry is added.

The mapping stores the profile revision and verification time as evidence of
the confirmed read, not a forever-current policy cache. No transaction spans
the two systems. A group can change after the read, so later publication,
checkout and entitlement commands must revalidate current panel facts and
expected revisions. This component does not claim atomic panel authorization.

## Verification and next integration

The initial binding suite passed 19 cases. The expanded binding, schema-19
upgrade, existing catalog/period upgrade, customer and WAL set passed 56 cases.
These use the real SQLite input/mapping transaction with a controlled read port,
not an installed panel endpoint. Cases prove unchanged previews before Save,
native local-only zero, changed/unavailable group rejection, one concurrent
commit, post-write rollback, owner/source/expiry checks, preserved newer input
and draft rebinding without publication. A second SQLite writer can commit
during both remote reads, proving no local write lock is held during I/O.

The upgrade retains existing rich catalog metadata, independent terms and a
pending period prompt; migration rerun is harmless and the original period
edit can finish afterward. The mapped group remains absent until a separate
confirmation. Ruff and strict typing pass across 232 source files.

The final binding set passed all 25 cases, including rejection of an unrepresentable
profile revision and recovery when one concurrent
validation fails only after the other confirmation commits. The test explicitly
orders that interleaving instead of assuming task-scheduling order. CI/Sonar,
actual panel implementation, configuration, administrative group selection
screens and live acceptance remain required before exposing this feature.
There is no completion-percentage credit or runtime deployment for this domain
boundary alone.

PR #42 final head `660fe50` passed all 1,076 Linux CI tests at
95% coverage, both required checks, an OK Sonar quality gate and zero unresolved
findings. This is local domain/read-port verification, not acceptance against
an installed panel endpoint. It merged at `6a4d039`; candidate schema 20 is not
deployed. The next adapter work is recorded in [catalog-group-interface.md](catalog-group-interface.md).
