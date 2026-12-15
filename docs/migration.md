# Migration requirements

No production changes are authorized by the development goal. Build and
rehearse migration on isolated copies before requesting a cutover.

The [commercial marker import](commercial-marker-import.md) supplies the old
catalog's names and exact aliases for native subscription reads without panel
enrollment. It is only a recognition bootstrap, not the complete business-data
import or evidence of cutover readiness.

Preserve the complete known-user directory, real payment history, pending and
paid-but-unapplied orders, subscription ownership and paid rights, referral
balances and qualification history, support tickets and attachment references,
FAQ IDs/routes/content, proxy metadata, external-source assignments and reminder
deduplication history. Keep a verifiable source archive even when records are
excluded from working reports, such as the owner's historical Stars tests.

Preserve the existing panel database schema, client identity, exact names,
credentials, access and subscription URLs. Import performs no panel DDL, client
rewrite, credential regeneration or per-client registration. Existing structured
TGID in desc supplies current owner; optional commercial markers retain their
existing meaning. Usernames do not establish ownership.

The user's clarified membership rule accepts any native client with a valid
TGID and recognized commercial desc markers, including manually created clients.
Do not require proof of creation, an old payment, CLI enrollment or a provenance
registry. Empty/unrecognized descriptions are excluded. This does not create
financial receipts or referral qualification. See
[the compatibility reassessment](panel-api-reassessment.md).

Do not import old trial accesses or their issuance/eligibility history into the
new trial system. The administrator may remove expired old records separately;
migration deletes none of them. Preserve the source archive, and keep actual
commercial payment/refund/support history independently from the fresh trial
eligibility rules.

The replacement uses the existing production Telegram account at cutover. Its
token is outside this development environment. The prototype uses an independent
test bot, so production attachment `file_id` values cannot be assumed usable in
prototype tests.

The rehearsal report must reconcile counts, financial totals, unresolved
operations, expiry/quota state, ownership and links. Exercise an interrupted
import, an idempotent rerun and rollback. Specify how operations arriving during
cutover are accounted for. Do not remove the source data until verification and
an explicitly approved retention decision.

The actual-copy rehearsal must also compare panel sqlite_master objects and
client values before/after first startup and reads. Include columns, indexes,
views and triggers, not just table names. It must need no enrollment CLI and
must report which existing clients match, do not match or have invalid markers. Ordinary
native traffic updates are accounted for separately. This rehearsal has not
been performed by the architecture-only review.
