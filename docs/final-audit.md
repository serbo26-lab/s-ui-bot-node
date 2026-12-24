# Candidate review and acceptance plan

[English](final-audit.md) | [Русский](final-audit.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Decision and evidence boundary](#topic-1)
1. [Verification method](#topic-2)
1. [Panel contract inventory](#topic-3)
1. [Routes, effects and representative checks](#topic-4)
1. [Unresolved implementation and policy boundaries](#topic-5)
1. [Ordered acceptance for the local operator](#topic-6)
<!-- /contents -->

The follow-up implementation for migrations 62 and 63 is tracked in
[PR 105 corrections](pr105-corrections.md). The optional conditional API was reviewed separately in panel PR #47. Consult the [integrated API contract](panel-contract.md) and [migration guide](migration.md) before applying historical conclusions. The observations and limitations below describe
the preceding reviewed revision and remain historical acceptance evidence.

<a id="topic-1"></a>

## Decision and evidence boundary

Review the assembled bot before deployment. This candidate is unsuitable for
an unattended migration or public sale. The [stack](status.md) is cumulative.
Application code, resources and tests at
`4ffd1b27c3f91f14ef62f73db14123d9917b5acd` were exercised with stock
[backend 1104c5929694](https://github.com/serbo26-lab/s-ui-node/tree/1104c5929694359a0c5997ab8b3b71536a4082e1)
and its frontend gitlink `c0454f0c783c1ed8a36bb3b0bfae40510800d488`.
Use the reviewed branch head for documentation and GitHub checks. A later
application change requires new evidence. No panel patch, upstream change,
merge or deployment was made. No production service, token or data was used.

The baseline had overlapping PRs, an unintegrated source catalog, a failing
type check and test-only composition. Work retained the published order and
migration formats, fixed a pinned upgrade test, joined the two independent
branches and connected payment intake, current ownership, service effects,
customer delivery and staff workflows. The shared composition now supports a
dedicated test path and an explicit release entry point. Rejected panel codecs
and example cards are regression fixtures only.

<a id="topic-2"></a>

## Verification method

- Python 3.14.10 passed Ruff lint and formatting, strict mypy for 652 source
  files and the repository data guard. The installed wheel passed dependency
  validation and imported the shared runtime, 61 ordered migrations and 1,133
  copy records without development dependencies. The locally built wheel
  SHA-256 was `2d30d02a834d73a0d73d574a5f9df25c789206620c74a0c510ac31828cf1f016`.
- All 16 opt-in cases and 177 related regressions passed in 64.64 seconds.
  Two added native cases verify a fresh invoice after a pre-claim refund
  and a separate paid client alongside the unchanged expired trial. The
  [harness instructions](cloud-acceptance.md) cover build, invented records,
  API readback, repeat actions and volume cases. The node was a synthetic
  assignment with no running agent. Telegram and Platega used fakes, including
  the two release startups and checkout. Real network calls went to the local
  panel, subscription listener and a controlled local source.
- The installed wheel initialized two populated v50 databases twice at v61. The
  funded and applied cases retained predecessor rows across nine tables,
  passed integrity and foreign key checks and left delivery, referral and
  correction queues empty. The rehearsal is independent of the legacy
  import. Its fixtures come from the new bot on #97.
- Targeted suites of 701 and 373 tests passed during review. The second
  includes withholding a prepared access message after full refund, before
  delivery, and refusing a mismatched recipient. These suites overlap.
- GitHub CI runs the complete Python suite with branch coverage on the PR
  head. Check the Python quality and SonarCloud results for that exact head.
  A status for an ancestor is insufficient. Do not total overlapping local
  test slices. The opt-in suite requires the separate binary.
- The [acceptance register](acceptance.md) retains pre-existing live evidence
  for twelve scoped scenarios. Nineteen rows are connected and one has code
  only. This run adds no live Telegram acceptance to any row.

<a id="topic-3"></a>

## Panel contract inventory

All API paths are relative to the configured native HTTPS apiv2 base. The
adapter uses the existing Token header, bounded responses, timeouts and no
redirects. The panel checks the token before dispatch in api/apiV2Handler.go.
The token is powerful. Restrict its storage and the target installation.
The service never opens a panel database, handles technical credentials as
a source of authorization, reimplements rendering or administers agents.

| Route or operation | Existing implementation and use | Evidence and limits |
| --- | --- | --- |
| GET clients | api/apiService.go LoadPartialData and service/client.go GetAll. Complete reduced inventory for ownership, new trials, transfers, audience counts, reminders and inspection. | Real list and repeated reads. Failed, malformed or duplicate inventory cannot establish absence. |
| GET clients?id=ID | ClientService.Get and getById. Revalidate exact identity, counters, policy and current markers. The inspection projects string link rows separately. | Real read after create, conversion, transfer, change, reversal and link probe. Configuration is discarded. |
| GET load | ApiService.LoadData and GetFinalSubURI. Keep only the published base URI. | Real native base matched both URLs. Do not guess missing values. |
| GET antiabuse/groups | api/ip_control.go registerIPControlRoutes. Require current group membership in the available names. | Real read. Missing and failed reads stop qualification. |
| GET nodes | api/nodeRoutes.go GetNodes. Project group membership and whole-node assignment readiness. | Real node metadata. Missing mode, protocol or template version reproduced an unsupported destination. No agent health inference. |
| GET antiabuse/settings | api/ip_control.go. Project effective group policy alongside nodes. | Real group projection. Zero-node publication is distinct from charge readiness. |
| GET antiabuse/clients?ids=ID | ipControlClients. Effective limit and known active count for the selected client. | Real observation with module disabled. Enabled traffic still requires the dedicated agent. |
| POST save, clients, new | ApiService.Save and ClientService.Save. Submit reviewed commercial or trial terms, technical Name and markers. S-UI owns generated configuration. | Real create, single claimed native attempt and readback. A lost response cannot authorize another write. |
| POST save, clients, editbulk | ClientService.Save, findInboundsChanges and preserveServerOwnedFields. Single-client conversion, renewal, change, reassignment, inherited terms and evidence-backed inverse. | Real conversion, renewal, changes, transfer and reversal. Existing config and links retained. No universal stale-write guard. |
| POST subConvert | ApiService.SubConvert calls util.GetExternalSub. Validate one approved URL, then discard expanded results. | Real disposable feed fetched once. A changed query was denied. Feed trust and resolver limitations are in the [source guide](external-sources.md). |
| Published subscription base plus exact encoded Name and format=happ or format=clash | Native subscription handlers under sub. The bot projects links and checks the owner before reveal or copy. The harness alone downloads rendered data. | Enabled HAPP and Clash returned 200. Disabled HAPP returned 400. Historical installation behavior still needs comparison. |
| Full edit, delete, bulk delete or dedicated reset | No application entry. Reviewed service/client.go Save and preserveServerOwnedFields. | No full edit, automatic deletion or standalone reset. A disposable bulk probe showed that posting changed links has no effect. |

No additional API was necessary to expose an existing service. The unresolved
guarantees below require technical behavior the present services do not offer.
There is no patched-panel result to compare. Closed panel #41–#45 and bot #76
remain outside the stack. See [disposition](panel-pr-disposition.md).

<a id="topic-4"></a>

## Routes, effects and representative checks

Test names in this table are stems below tests/test_. The ledger contains
additional evidence for repeated actions, cancellation and authorization.

| Functions | Entry and persistence path | Representative checks |
| --- | --- | --- |
| F01–F03 | Private start, menu, Interface and welcome. Shared menu policy, SQL entities, durable refresh and role guards. | welcome_editor, menu_policy_runtime, menu_receipts |
| F04–F06 | FAQ, instruction shortcuts and Information. Stable content IDs, inherited visibility, document URLs, ordered links and contextual return. | faq_browser, faq_editing, instructions, information_browser |
| F07–F08 | Support and staff directory. Ticket messages, albums, private notes, assignment, closure and independent notices. | support_browser, support_publisher, support_closure_runtime |
| F09 | Interface text groups, slot previews, placeholder validation and revision checks. | section_texts, text_editing |
| F10–F12 | Sales, drafts, independent periods, binding, publication, early window and reviewed moves. | catalog_period_editing, catalog_transfers, catalog_storefront |
| F13–F15 | Owned paid and current new-trial cards. Native detail, effective IP policy, hidden URLs, exact reveal and copy. | subscription_browser, native_subscription_reads, native_subscription_urls |
| F16–F18 | Purchase, open order, selected renewal and change. Immutable review, financial and application fences, independent readback and CTA. | customer_checkout, commercial_runtime, access_lifecycle, native_paid_application |
| F19 | New trial entry, settings, grant history, end observation and inherited basis. No legacy trial enrollment. | trial_issuance, trial_settings_ui, trial_history, native_trial_conversion, catalog_transfers |
| F20–F22 | Profile, Users and support/payment return. Current admin rights, actor-scoped histories, native reads, referrals and paging. | accounts, admin_profile, user_directory_ui |
| F23 | Payments. Staff search, authorized local closure, receipt reconciliation, manual service, adjustments and proof-backed correction. | accounts, payment_recovery, service_corrections |
| F24–F26 | Restrictions, broadcast and direct messages. Confirmed targets, administrator exclusion, durable per-part delivery and restart. | customer_restriction_guard, broadcast_recovery, direct_message_ui, dispatch_volume |
| F27 | Referral start, qualification, discount policy and full reversal. Only proven execution can contribute. | commercial_runtime, accounts, migration_rehearsal |
| F28–F29 | Reminder passes and Telegram proxies. Independent eligibility rules, delivery receipts, access-dependent actions and approved public fallback. | reminder_sending, reminder_delivery_ui, proxy_rights, proxy_ui |
| F30–F31 | Sales source administration, checks, refresh and monitoring. Explicit source failure and current period projections. | external_source_controllers, external_source_projection, monitoring_money, monitoring_ui |
| F32 | Export schema, inspect, stage, restore and read-only comparison. Imported archives cannot activate workers. | migration_rehearsal, stand/test_native_runtime.py |
| Service | Separate private and release admission. Owned polling, schema guards, private files and cleanup. | service, prototype_runtime, payment_prototype_lifecycle, stand/test_native_runtime.py |

<a id="topic-5"></a>

## Unresolved implementation and policy boundaries

1. **F11, F17–F19 and F23.** A zero pair means reset in the native save
   operation. Posting two stale zeroes after traffic arrived could move
   consumption to lifetime totals. A preservation operation must stop in
   this case. Never fabricate nonzero traffic. Even for a positive pair, an
   operator can change commercial fields between final read and write.
   A panel-side expected identity and state check with explicit preservation
   would be separate work. Keep external editors out of the acceptance window.
2. **F19.** Retention eligibility can be assessed. Automatic deletion is
   absent. Native deletion targets a numeric ID with no conditional owner,
   creation or grant check. Require an atomic identity predicate and a
   coordinated checkout fence before any future destructive workflow.
3. **F30.** Editing a source affects the catalog, checks and desired audience.
   It does not update client links. Bulk edit restores old links and a full
   edit resubmits configuration and can overwrite manual rows. A conditional
   link operation preserving unrelated rows and current counters requires
   separate panel approval. The inspection only compares projected results.
4. **F23 and F27.** Independent provider status, exact transaction and verified
   amounts are required. The cumulative refund field needs merchant confirmation.
   Partial and disputed amounts cannot trigger destructive corrections.
   An unproved or superseded contribution requires a human decision.
5. **F32.** The original source database and a verified source export were
   unavailable. The normalized exchange is a rehearsal format. Source-specific
   extraction, legacy evidence mapping, working historical payment projections,
   in-flight transactions, media portability and authorized cutover are open.
   The staged file is intentionally barred from activation. A synthetic
   migration cannot establish equivalence to the old deployment.

<a id="topic-6"></a>

## Ordered acceptance for the local operator

1. Verify the approved Git revisions, clean checks, dependency lock, private
   test identity and absence of an active webhook. Confirm the exact dedicated
   installation with the owner. Stop on any mismatch. Never use an unrelated
   running service. Check storage before backups. Restore both systems to
   independent isolated copies and rehearse rollback without enabling intake.
2. Reproduce the local suite, inspect a reviewed legacy mapping and reconcile
   schema, clients, raw identity fingerprints, aliases, unmatched records,
   subscriptions, historical totals, open obligations, referral basis, marks
   and media under the correct identity. Resolve the F32 blockers first.
3. On the dedicated panel verify supported and unsupported groups, real node
   assignment, observed IP limits with the module enabled and disabled, quota,
   expiry and both subscription formats on active, disabled and expired cards.
   Compare exact technical identity before and after each supported write.
   Recheck manual clients, ownership loss, group changes and unknown replies.
4. Use only a designated sandbox merchant. Compare method, amount, currency,
   authorization, status and settlement against independent provider reads.
   Repeat callbacks out of order, restart after send, recover a missing result,
   test late payment, manual service, partial/full returns and disputes.
   Verify no second grant or referral contribution. Reconcile all review rows.
5. Use one dedicated Telegram bot with an administrator and two independent
   test customers. In one grouped pass on Desktop, Android and iOS, check
   ordinary and large type, long names, media, native formatting, copy
   limits, keyboard visibility, Back and Close, stale callbacks, identity
   revocation and restart across the route table. Check real receipt of
   broadcasts, support, reminders and post-application messages. Keep test
   records private and redact raw links, user identities and payment data.
6. Run an agent-backed soak. Monitor memory, WAL growth, queue lag, Telegram
   pacing, provider throttling, refresh failures and duplicate prevention.
   Stop on loss of state or ownership. Preserve every new receipt before a
   rollback and reconcile the delta. Obtain owner approval separately for
   changes to the panel, live migration, deployment and merge.
