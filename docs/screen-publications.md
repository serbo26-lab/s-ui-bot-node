# Compact screen replacement receipts

Status: candidate migration 16. The dedicated runtime still uses schema 15;
deployed migrations 1–15 are immutable. This change precedes the shared
administrative customer profile and does not implement that profile.

`ScreenPublisher` keeps a receipt when binding a compact screen to a known
private message. The pending receipt, active navigation binding and actual
previous source commit together before network I/O. If the preceding screen
also has an uncertain replacement, its protected sources carry forward to the
new pending receipt. Prepared contexts without a bound message protect nothing.
History publication selects the same ownership receipt with its frozen jobs;
its existing complete-job/current-binding checks confirm that receipt. Mixed
compact/history replacement chains therefore retain the same source lineage.

Upgrade retains pending ownership from existing support publications' explicit
replacement references and navigation timestamps. It does not invent a completed
delivery or enroll historical original messages for deletion.

The body and lower controls must acknowledge the requested private chat and
message. An explicit already-requested-state response can confirm the fixed
body edit. An unrelated chat/message response, timeout or failed controls leaves
the replacement pending. The completed receipt also requires the same current
navigation binding, so a delayed result cannot confirm a superseded generation.
Shared target validation is used by content edits and the delivery runner.

Support companion cleanup consults these receipts before selecting or executing
deletes. Pending replacements protect the actual history or its own inline form
generation. The protection is actor/message-specific and survives application
reconstruction. A positively confirmed screen releases the old companion
ownership while retaining the reused message. Historical context remains usable
for authorized Back restoration.
Held ready deletes are excluded before the recovery batch limit. Expired
inflight work can still reconcile its uncertainty, then remains held without
issuing another delete. Other ready actors are not delayed by those holds.

These records establish ownership protection, not an automatic resend queue or
a human read receipt. Unknown new sends are not repeated. An uncertain compact
edit leaves prior callbacks inert, and a subsequent explicit screen can replace
that known target. Expiring navigation removes its associated transient holds.
Original user input remains governed by its separate accessible-history proof.

Focused regressions and broader CI/Sonar are still required. Tests use synthetic
data and exercise positive and uncertain responses, transitive replacement,
rollback, current binding, restart and preserved ordinary-history companions.
No panel or production changes are involved.
