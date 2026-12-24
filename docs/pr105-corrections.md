# PR 105 corrections

[English](pr105-corrections.md) | [Русский](pr105-corrections.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Operational limits at PR #105](#topic-1)
1. [Initial correction review](#topic-2)
1. [Validation record](#topic-3)
<!-- /contents -->

<a id="current-operational-limits"></a>

<a id="topic-1"></a>

## Operational limits at PR #105

Migration 63 appends native command outcomes without editing the earlier
migration SQL. Independent card observations cannot establish that the bot
made a rejected change. Matching unknown outcomes stay ineligible for automatic
reversal. The [service guide](service.md) describes the two intake policies,
background activity and restart constraints. Historical activation rechecks
the logical candidate under the database writer lock. The old import archive,
provider sandbox and actual client delivery need their own evidence.

<a id="topic-2"></a>

## Initial correction review

The starting revision is `dfd6122bf24888b9c1f447149cfe0ab8c31bc4ee`.
The code review covered F01–F32. This follow-up implements C01–C09 and
the incomplete lifecycle paths identified by that review.

The implementation is committed to PR #105. The latest-head GitHub checks
are the authoritative automated result. Final deployed and visual acceptance
remains separate from these code changes.

| Finding | Current implementation |
| --- | --- |
| C01 | Expired remaining-time changes receive an explicit pre-send outcome. Paid orders retain refund evidence. Free orders release their hold. Renewal accepts a normal observed reset-cycle advance. |
| C02 | Customer confirmation can dismiss an issued invoice while retaining provider reconciliation and its financial fence. |
| C03 | Polling has bounded concurrency and retains the per-actor intake lock. Startup initializes local storage before workers and tolerates temporary panel unavailability. |
| C04 | Fifteen history rows include a reference, operation and state. Customer details omit provider internals. Preview compares purchased and resulting quota. |
| C05 | Trial cards and reminders use a neutral SQL-backed trial label. |
| C06 | A validated IANA timezone is shared by presenters. Logs retain an allowlisted operation code and component. |
| C07 | Read-only legacy data extraction, combined historical reads, payment events, ordered albums, reminder archives and explicit offline activation are implemented. Actual-copy acceptance remains deferred. |
| C08 | Conditional native save API proposed in a separate panel branch. The bot can use it for zero-counter preservation, trial pruning and source reconciliation. Default configuration retains the existing API. |
| C09 | Test-only repository facades moved to test support. |

Panel [PR #47](https://github.com/serbo26-lab/s-ui-node/pull/47) wraps its existing save transaction with an opaque
read/compare precondition. It adds no database objects, enrollment records,
workers or alternative reset behavior. It was reviewed separately. The integrated panel includes this API. Check the [current contract](panel-contract.md) before enabling it.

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

The original correction review used isolated automated tests. Track current
Telegram, panel and merchant validation separately in [acceptance](acceptance.md).
The original review did not perform a production change.

<a id="topic-3"></a>

## Validation record

The local targeted checks cover paid/free expiry boundaries, duplicate
application, dismissal without releasing a live invoice, source removal with
manual link preservation, original-grant cleanup, conditional HTTP writes,
read-only source extraction, FAQ hierarchy, album order, reminder records and
approval-file path restrictions. Ruff and strict mypy check the complete
application. The assembled GitHub CI runs the full unit suite and coverage.

Sonar findings are corrected in source and tests without suppressions or
analysis exclusions. The correction commits keep the existing migrations
1–61 unchanged. The separate API PR has its own native tests, race detector,
lint and Sonar checks.

Linux service sockets and symbolic-link permission cases require the Linux CI
runner. Windows cannot reproduce those operating-system checks. The paired
local HTTPS harness and its synthetic dependencies are documented in
[cloud acceptance](cloud-acceptance.md).
