# Migration requirements

No production changes are authorized by the development goal. Build and
rehearse migration on isolated copies before requesting a cutover.

Preserve the complete known-user directory, real payment history, pending and
paid-but-unapplied orders, subscription ownership and paid rights, referral
balances and qualification history, support tickets and attachment references,
FAQ IDs/routes/content, proxy metadata, external-source assignments and reminder
deduplication history. Keep a verifiable source archive even when records are
excluded from working reports, such as the owner's historical Stars tests.

Preserve panel client identity, names, credentials and active subscription URLs.
Translate legacy metadata only after checking actual records and ambiguity.
Descriptions can support an import investigation but must not silently assign
ownership where evidence is incomplete.

The replacement uses the existing production Telegram account at cutover. Its
token is outside this development environment. The prototype uses an independent
test bot, so production attachment `file_id` values cannot be assumed usable in
prototype tests.

The rehearsal report must reconcile counts, financial totals, unresolved
operations, expiry/quota state, ownership and links. Exercise an interrupted
import, an idempotent rerun and rollback. Specify how operations arriving during
cutover are accounted for. Do not remove the source data until verification and
an explicitly approved retention decision.
