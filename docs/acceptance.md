# Function acceptance register

This fixed register replaces the withdrawn weighted progress percentage.
It follows the agreed functional scope; changes to scope require an explicit
decision. A feature's internal modules, PR count and test count are not separate
completed functions. Evidence applies only to the boundary stated in each row.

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

## Functions

| ID | Function | State | Boundary or remaining work |
| --- | --- | --- | --- |
| F01 | Start, menu and keyboard refresh | Verified on the stand | SQL content, native keyboard delivery and restart evidence recorded |
| F02 | Welcome editor | Verified on the stand | Variables, native entities, preview and retained SQL edits |
| F03 | Main-menu visibility | Verified on the stand | Confirmation, existing data preservation and withdrawn-entry guards |
| F04 | Customer FAQ | Verified on the stand | Tree browsing and contextual return |
| F05 | FAQ administration | Verified on the stand | Pages, links, order, visibility, editing and confirmation |
| F06 | Information section | Verified on the stand | Content, links, visibility and configured feedback |
| F07 | Customer support | Verified on the stand | Creation, replies, history, attachments and albums |
| F08 | Support administration | Verified on the stand | Directory/search, reply, notes, lifecycle, notices and shared profile entry |
| F09 | Informational text editor | Connected | Shared SQL editor works; the full agreed editable-slot set is incomplete |
| F10 | Tariff drafts and independent periods | Verified on the stand | Metadata, price, days, quota and reset parameters; no live sale claim |
| F11 | Native group selection | Code implemented | The typed adapter read native groups, node memberships and IP policy on the designated panel. End-to-end selection and reassignment remain outstanding |
| F12 | Tariff publication and withdrawal | Connected | Confirmed visibility, all-state editing, ordering, checked removal, last-period protection and offer previews connected. Renewal-window settings and final acceptance remain outstanding |
| F13 | Owned subscription cards | Verified on the stand | Native marker ownership, same-message arrows, restart, API failure/recovery and finite cyclic reset display exercised; existing native clients/schema preserved |
| F14 | HAPP/Clash reveal and copy | Connected | PR #82 UI/copy/restart accepted on the dedicated bot; installed native HAPP endpoint returns 400 and requires panel-owner resolution; PR remains unmerged |
| F15 | Subscription IP limit and active IP count | Connected | Existing client IP status is rendered for the selected paid or new-trial card. The designated panel returned a known policy with its IP module disabled. Final acceptance must also exercise an enabled module with actual observed traffic |
| F16 | Purchase | Code implemented | Storefront and receipt-driven native purchase application are connected. New access and retained-trial conversion use native saves with durable readback. Customer confirmation, checkout, notification and full provider-to-panel acceptance remain outstanding |
| F17 | Renewal | Not started | End-to-end native renewal and recovery required |
| F18 | Tariff change | Code implemented | Pricing component exists; qualified native application and UI required |
| F19 | New trial lifecycle | Connected | Issuance, uncertain recovery, repeat history, shared cards and settings are connected. Native conversion was tested; checkout eligibility, retention and basis updates remain outstanding |
| F20 | Customer profile | Not started | Complete real commercial/referral view required |
| F21 | Shared administrative profile | Connected | Identity/support/directory entry works; full commercial and restriction projections required |
| F22 | Administrative user directory | Connected | All/search/pages/profile return and restart exercised on the dedicated bot; candidate integrates actual new-grant reads for Active, whose complete stand acceptance remains required |
| F23 | Administrative payment directory/actions | Code implemented | Financial reads/recovery components exist; complete administrative UI required |
| F24 | Customer restrictions | Verified on the stand | Actual reason/cancel/confirm/unblock, exact directory return, administrator protection, ordinary message/callback restriction, restart, rejected old admin callback, owned-card read after unblock and original-role restoration exercised; native clients/schema preserved |
| F25 | Broadcasts | Connected | Checked assembled candidate and preview-reuse correction passed CI/Sonar and actual four-audience/native-formatting/URL/restart/cancel acceptance; successful nonadministrator text/photo delivery still needs the second authorized test actor |
| F26 | Direct customer message | Verified on the stand | Actual numeric/exact/ambiguous-name search, explicit choice/cancel, native bold preview/edit, restart/refresh, confirmed delivery and terminal Telegram rejection; repeated refresh creates no new send |
| F27 | Referrals | Not started | Qualification, rewards, discounts, reversals and UI required |
| F28 | Expiry reminders | Connected | Combined administration/paid-delivery block passed CI/Sonar and actual template/manual/automatic/history/restart/error acceptance; real commercial CTA, genuine new-trial lifecycle acceptance and legacy-history cutover remain outstanding |
| F29 | Telegram proxy catalog | Connected | Full CI/Sonar and combined actual metadata/paid-public/pagination/shared-switch/restart/native-error acceptance passed; genuine-new-trial rights and final deletion through Telegram remain unaccepted; no installers |
| F30 | External subscription sources | Code implemented | Separate candidate implements confirmed catalog, text/TXT/URL input, source checks, assignment previews, navigation and bounded refresh; root activation, migration, native links application and actual acceptance remain incomplete |
| F31 | Administrative monitoring | Connected | Assembled CI/Sonar and actual admin periods, refresh, return and restart passed. Ordinary-customer actions, genuine trial, unavailable-source handling and remaining entry/application/refund projections are outstanding |
| F32 | Legacy import and cutover rehearsal | Not started | Source-preserving import, unchanged-panel proof, reconciliation, recovery and rollback required |

Current recorded distribution: 12 verified on the stand, 11 connected, 5 code
implemented and 4 not started. The register follows candidates across branches;
F30's independent source candidate is not included in this monitoring checkout.
These are counts of the defined functions, not
an effort estimate or a production-readiness percentage. A green check does not
advance a row without its corresponding scenario evidence.

## Delivery order

1. Finish the panel PR disposition and remove the rejected integration target.
2. Prove unchanged-panel migration and marker recognition on an isolated copy.
3. Finish owned subscriptions, authoritative URLs and native IP observations.
4. Finish purchase, then renewal and tariff change as complete scenarios.
5. Complete new trials and the remaining agreed customer/admin functions.
6. Complete import, operational recovery, client acceptance and cutover rehearsal.

Production remains unchanged. Test deployment uses the dedicated bot and stand.
Panel code changes stay PR-only. Full completion additionally requires the
agreed Desktop/mobile/display variants, privacy and operational acceptance.
