# PR 105 correction progress

The starting revision is `dfd6122bf24888b9c1f447149cfe0ab8c31bc4ee`.
The code review covered F01–F32. This follow-up implements C01–C09 and
the incomplete lifecycle paths identified by that review.

Work is in progress. This file records continuation state and will be updated
with the final revision and automated check results.

| Finding | Current implementation |
| --- | --- |
| C01 | Expired remaining-time changes receive an explicit pre-send outcome. Paid orders retain refund evidence. Free orders release their hold. Renewal accepts a normal observed reset-cycle advance. |
| C02 | Customer confirmation can dismiss an issued invoice while retaining provider reconciliation and its financial fence. |
| C03 | Polling has bounded concurrency and retains the per-actor intake lock. Startup initializes local storage before workers and tolerates temporary panel unavailability. |
| C04 | Fifteen history rows include a reference, operation and state. Customer details omit provider internals. Preview compares purchased and resulting quota. |
| C05 | Trial cards and reminders use a neutral SQL-backed trial label. |
| C06 | A validated IANA timezone is shared by presenters. Logs retain an allowlisted operation code and component. |
| C07 | Read-only HOTFIX166 extraction, combined historical reads, payment events, ordered albums, reminder archives and explicit offline activation are implemented. Actual-copy acceptance remains deferred. |
| C08 | Conditional native save API proposed in a separate panel branch. The bot can use it for zero-counter preservation, trial pruning and source reconciliation. Default configuration retains the existing API. |
| C09 | Test-only repository facades moved to test support. |

Panel [PR #47](https://github.com/serbo26-lab/s-ui-node/pull/47) wraps its existing save transaction with an opaque
read/compare precondition. It adds no database objects, enrollment records,
workers or alternative reset behavior. It remains a separate PR for review.

Set `panel.conditional_client_writes = true` only with that API installed.
The default keeps the original adapter and explicitly describes unavailable
cleanup/application in administration. A stale conditional edit is rejected,
and uncertain financial commands retain their existing readback requirement.

The expiry-change policy preserves the original bill. A remaining-time paid
change that outlives its original expiry requires a verified refund, and the
operator sees that disposition. A free expired change releases its hold.
Invoice dismissal retains its existing financial fence while the provider
can still accept money. These outcomes preserve the evidence for late events.

The source adapter requires a reviewed settings/tariff map. It never derives
old paid technical terms from today's tariff. An unproved or in-flight legacy
obligation blocks activation until source reconciliation. Current normalized
fixtures cannot establish compatibility with a specific deployed database.

Only isolated automated tests are permitted for this change. Telegram visual
acceptance, deployed-panel integration, merchant calls and production changes
are deferred by the owner.
