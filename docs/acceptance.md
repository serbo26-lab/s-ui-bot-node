# Function acceptance register

[English](acceptance.md) | [Русский](acceptance.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

The pull request suite exercises ten synthetic customers sharing one SQLite
ledger across purchase, renewal and plan change. Each phase restores a backup
after the first worker pass and replays pending work. Additional cases cover
fee discrepancies, quota suspension during checkout and reminder suppression
across a batch boundary. These tests use in-process substitutes for the panel
and payment provider. They do not establish live deployment readiness.

The offline checkout test sends invoice creation and status requests through
the production HTTP adapter with an in-memory transport. With and without a
customer fee, a pending response and a timeout grant no access. Two confirmed
responses produce one panel write and preserve the price and fee separately.

The retained-trial regression issues a trial twice for the same owner, checks
that a pending or mismatched payment leaves it intact, and converts it with
and without a customer fee. Reopening SQLite and replaying fulfillment must
preserve the client ID, owner, expiry and both subscription URLs. This test
checks URL identity only. Fetching profiles requires a panel with active nodes.

<!-- contents -->
**Contents**

1. [States](#topic-1)
1. [Functions](#topic-2)
1. [Original delivery order (historical)](#topic-3)
1. [Conditional link inspection follow-up](#topic-4)
1. [Display follow-up](#topic-5)
<!-- /contents -->

This fixed register replaces the withdrawn weighted progress percentage.
It follows the agreed functional scope; changes to scope require an explicit
decision. A feature's internal modules, PR count and test count are not separate
completed functions. Evidence applies only to the boundary stated in each row.

<a id="topic-1"></a>

## States

- **Not started**: the actual function is not implemented. A demonstration or
  generic storage helper does not establish implementation.
- **Code implemented**: relevant implementation exists, but the complete
  application scenario is not connected.
- **Connected**: application routing is connected; complete live acceptance is
  still missing. A partial connected screen is not complete function acceptance.
- **Verified on the stand**: the stated scenario was exercised through actual
  Telegram and the applicable test-panel API, including relevant failure,
  repeated-action and restart cases. Remaining cross-client acceptance is
  tracked separately; it must not be inferred from component tests.

<a id="topic-2"></a>

## Functions

| ID | Function | State | Boundary or remaining work |
| --- | --- | --- | --- |
| F01 | Start, menu and keyboard refresh | Verified on the stand | SQL content, native keyboard delivery and restart evidence recorded |
| F02 | Welcome editor | Verified on the stand | Variables, native entities, preview and retained SQL edits |
| F03 | Main-menu visibility | Verified on the stand | Confirmation, existing data preservation and withdrawn-entry guards |
| F04 | Customer FAQ | Verified on the stand | Tree browsing and contextual return. New subscription selector and routes checked offline only |
| F05 | FAQ administration | Verified on the stand | Pages, links, order, visibility, editing and confirmation |
| F06 | Information section | Verified on the stand | Content, links, visibility and configured feedback. New fixed document slots tested locally only. |
| F07 | Customer support | Connected | Numbered pages and the latest-message shortcut need client verification. Previous evidence follows. Creation, replies, history, attachments and albums |
| F08 | Support administration | Connected | The new automatic ticket presentation needs client verification. Previous stand coverage includes directory/search, reply, notes, lifecycle, notices and shared profile entry |
| F09 | Informational text editor | Connected | Shared editor and grouped section inventory connected. See [text editing](sql-text-editing.md). Real client review remains outstanding |
| F10 | Tariff drafts and independent periods | Verified on the stand | Metadata, price, days, quota and reset parameters; no live sale claim |
| F11 | Native group selection | Connected | [Interrupted transfer recovery](catalog-group-binding.md#recover-an-interrupted-tariff-move), persistent progress and readback exercised on three synthetic clients on a native build. Check the real stand separately. The [WARP selection](catalog-group-binding.md#warp) for offers and trials is connected. Verify actual registration and subscription output separately on the stand. |
| F12 | Tariff publication and withdrawal | Connected | Group readiness at preview and confirmation, hidden renewals, all-state editing, ordering, checked removal, last-period protection and offer previews connected. Renewal window is configurable. Final acceptance remains outstanding |
| F13 | Owned subscription cards | Connected | The revised subscription pager and connection screen have local dispatcher coverage only. Previous stand evidence follows. Native marker ownership, same-message arrows, restart, API failure/recovery and finite cyclic reset display exercised; existing native clients/schema preserved |
| F14 | Delivery and copy controls for five formats | Connected | Verify details expansion, inline code, long addresses, ordinary fallback and copy buttons on actual clients. Current native test returned HAPP and Clash for active access and rejected disabled HAPP. The previous installation discrepancy is unresolved. |
| F15 | Subscription IP limit and active IP count | Connected | Existing client IP status is rendered for the selected paid or new-trial card. The confirmed-excess timestamp and staff per-subscription active IP, limit and last-online fields are connected to native reads and covered by synthetic Telegram regressions. Final acceptance must exercise an enabled module with actual observed traffic and a confirmed restriction on the designated updated panel |
| F16 | Purchase | Connected | Configured payment runtime, current review, referral charge, grant conversion, native application and delivery are wired. Isolated S-UI accepted a fresh purchase after a pre-send refund. Live provider and client acceptance is outstanding. |
| F17 | Renewal | Connected | Reviewed window, periods, checkout and recovery. Conditional API preservation supports zero counters. Regular cycle advancement has a checked renewal path. Current revision needs stand acceptance. |
| F18 | Tariff change | Connected | Paid, equal-rate and full acquisition paths are wired. Native policy limitations and live acceptance remain |
| F19 | New trial lifecycle | Connected | Issuance, conversion, completion and optional conditional retention cleanup are wired. Cleanup checks original native creation identity and checkout fences. The local native harness checks expiry cleanup. Confirm dedicated stand behavior separately. |
| F20 | Customer profile | Connected | The active access summary, expandable totals and the subscriptions shortcut need client acceptance. Private identity, service date, discounts, invitation history and order history. Verify actual links and grouped navigation. |
| F21 | Shared administrative profile | Connected | Directory, support and payment records return to the same profile. Native paging, income, referrals and direct messaging connected. Check actual layout and delivery. |
| F22 | Administrative user directory | Connected | All/search/pages/profile return and restart exercised on the dedicated bot; candidate integrates actual new-grant reads for Active, whose complete stand acceptance remains required |
| F23 | Administrative payment directory/actions | Connected | Staff filters, search, shared history, safe unsent closure, reviewed manual service, transaction recovery and readback. Private payment alerts and delayed readback have offline coverage. Live alert delivery remains to be checked. Verified full refunds settle definite rejections. An automatic inverse requires acknowledged service and matching readback. |
| F24 | Customer restrictions | Verified on the stand | Actual reason/cancel/confirm/unblock, exact directory return, administrator protection, ordinary message/callback restriction, restart, rejected old admin callback, owned-card read after unblock and original-role restoration exercised; native clients/schema preserved |
| F25 | Broadcasts | Connected | Checked assembled candidate and preview-reuse correction passed CI/Sonar and actual four-audience/native-formatting/URL/restart/cancel acceptance; successful nonadministrator text/photo delivery still needs the second authorized test actor |
| F26 | Direct customer message | Verified on the stand | Actual numeric/exact/ambiguous-name search, explicit choice/cancel, native bold preview/edit, restart/refresh, confirmed delivery and terminal Telegram rejection; repeated refresh creates no new send |
| F27 | Referrals | Connected | Binding, distinct execution, discounts and three reviewed modes. Full adjustments reverse the affected contribution. Verify import and merchant evidence separately. |
| F28 | Expiry reminders | Connected | Combined administration/paid-delivery block passed CI/Sonar and actual template/manual/automatic/history/restart/error acceptance; renewal and purchase actions wired and checked offline. Live commercial delivery, new-trial lifecycle acceptance and legacy-history cutover remain outstanding |
| F29 | Telegram proxy catalog | Connected | Full CI/Sonar and combined actual metadata/paid-public/pagination/shared-switch/restart/native-error acceptance passed; genuine-new-trial rights and final deletion through Telegram remain unaccepted; no installers |
| F30 | External subscription sources | Connected | Catalog, assignment, refresh and optional conditional native application/removal are wired. The paired local harness checks manual rows, revocation and stale revisions. Dedicated stand acceptance remains outstanding. |
| F31 | Administrative monitoring | Connected | Assembled CI/Sonar and actual admin periods, refresh, return and restart passed. Entry, application and adjustment projections are connected. Verify them with ordinary users on the current stand |
| F32 | Legacy import and cutover rehearsal | Code implemented | Read-only legacy data extraction, working historical projections, albums, reminder archive and explicit offline activation are implemented. Actual-copy reconciliation and cutover acceptance are deferred. |

The table follows implementation across the candidate branches. Earlier stand
results describe the recorded runs on those branches. Recheck the combined
candidate before release. Local native evidence is in [cloud acceptance](cloud-acceptance.md).

<a id="topic-3"></a>

## Original delivery order (historical)

1. Finish the panel PR disposition and remove the rejected integration target.
2. Prove unchanged-panel migration and marker recognition on an isolated copy.
3. Finish owned subscriptions, authoritative URLs and native IP observations.
4. Finish purchase, then renewal and tariff change as complete scenarios.
5. Complete new trials and the remaining agreed customer/admin functions.
6. Complete import, operational recovery, client acceptance and cutover rehearsal.

Production remains unchanged. Test deployment uses the dedicated bot and stand.
Panel code changes stay PR-only. Full completion additionally requires the
agreed Desktop/mobile/display variants, privacy and operational acceptance.


<a id="topic-4"></a>

## Conditional link inspection follow-up

The running test service used schema 68 with conditional writes enabled and
empty feed approvals. The catalog and new trial history were empty. A separate
Linux process used the same panel executable with disposable databases. Both
API profiles passed the native suite, including checkout with synthetic
payment evidence, renewal, tariff change, retention cleanup, link conflicts
and restart. A second published offer in the starting group kept its client
unchanged when three clients of the first offer moved.

The migration comparison counted active, paused and expired cards. With no
approved native feed it reported the excluded source ID. Approving the feed
changed only the predicted active card. Neither inspection changed the staged
database or panel. Actual legacy data, Telegram delivery and live billing
were outside this run.

<a id="topic-5"></a>

## Display follow-up

Support history and adaptive quantities are **Connected**. Test an older
page, a subsequent answer, a private note, hidden UI, closure, mixed traffic
units and the last minute of access. The dispatcher fixtures alone do not
establish Telegram client acceptance or change an earlier stand verdict.

Migration 70 stores private notes only in the bot database by panel key, owner and client ID. The editor rechecks ownership before writing. Card links and native copy buttons share the same fresh client snapshot. Old connection callbacks reopen the card. Opening the details block and copying are local Telegram actions without bot callbacks.

F14 — verify both import buttons across two subscriptions after forward and backward navigation. Include two long names with identical displayed prefixes and suffixes. Compare each imported and copied URL to the full name of the selected client. Check note isolation, cancellation, missing apps and retry.
