# Panel API compatibility reassessment

Date: 2026-12-15. Status: architecture review; implementation stopped.

The previous integration proposal does not satisfy the migration requirement.
Panel PRs #41–#45 must not be merged as the integration baseline. Bot PR #76
depends on that proposal and must not proceed to acceptance or deployment.
Passing code checks do not establish compliance with this requirement.

This review changes no panel source, PR state, database or running service.
It does not claim that migration has been rehearsed. No new tests were started
in this documentation-only step. Source findings and future acceptance are separated.

## Required boundary

The existing S-UI database must be usable as copied, without adding integration
columns, tables, indexes or triggers, rewriting clients for enrollment, or
registering subscriptions through a CLI. The bot uses existing structured
`desc` metadata and native client identity. A Telegram ID alone must not enroll
an independently created panel client into bot subscription management.

Customers, commercial catalog, source provenance, orders, financial evidence,
attempts, scheduling and notification state belong in the bot database. The
panel continues to own credentials, rendering, groups, assignments, enforcement
and its existing technical reconciliation. There is no second ownership,
integration, revision, financial or access-control registry in the panel.

An API addition is justified only by a specific native capability that exists
but is not exposed sufficiently. It must call the existing service logic. A
missing distributed guarantee is not permission to introduce a new panel
subsystem or silently modify native behavior.

## Evidence and scope

The reviewed panel main is `1104c5929694359a0c5997ab8b3b71536a4082e1`. Its
inspected `api`, `service`, `database`, `nodes` and `antiabuse` sources match the
earlier `5aceb1610d0f6bca046bdb979c07fdcb5b5ff604` reference. PRs were inspected
against their actual stacked bases, rather than treating an ancestor's changes
as new changes in every PR.

The legacy reference is HOTFIX166 `bot.py`, SHA-256
`3bd4e82e4e8bc915f8f0fa41e6e84ef4228c0c3884e6e12977f26b2557bca855`.
The approved functional notes use existing `TGID`, `PLAN`, `PERIOD`,
`PERIOD_DAYS` and `TEST` metadata and preserve existing client ID, Name and URLs.
The actual source, not a proposed binding model, determines what evidence is
available for import. No real client identities or operational addresses are
included in this document.

## Review by PR

| PR and reviewed head | What the bot needs | What the proposal changes | Disposition |
| --- | --- | --- | --- |
| [#41](https://github.com/serbo26-lab/s-ui-node/pull/41), `603cbf5` | A documented inventory of native reads/writes, authentication, returned fields and genuine API gaps | Contract and validation only; no runtime schema change. It nevertheless assumes opaque panel-issued profiles, independent integration credentials, customer bindings, monotonic revisions and durable paid commands | Replace the incompatible contract. Keep transport limits, accurate field semantics, privacy requirements and synthetic examples. Do not retain architectural promises that require new panel storage |
| [#42](https://github.com/serbo26-lab/s-ui-node/pull/42), `842fd2e` | Existing group names, assignments, effective native IP policy and eligibility for bot catalog selection | Five new tables, a new client-group index, explicit integration/group enrollment, hashed credential storage, opaque profile IDs, persisted fingerprints/revisions, cursor state, startup and backup integration | Remove the integration/profile storage and enrollment. Use existing token authentication, exact group names and current native APIs. Keep catalog selection and optional observations in the bot database. Reuse native group/policy calculations where a narrow read projection is genuinely needed |
| [#43](https://github.com/serbo26-lab/s-ui-node/pull/43), `bc2fbd5` | Resolve current owner and bot origin while preserving existing native client identity | `bot_subscription_bindings`, mandatory per-client CLI enrollment, generated subscription IDs, persistent kind/label/revocation/retirement, client/binding triggers and backup/restore changes | Remove the panel binding table, CLI and associated triggers. Do not require per-client registration. Resolve current TGID from `desc`; determine bot origin from existing metadata and imported bot provenance, subject to the limits below |
| [#44](https://github.com/serbo26-lab/s-ui-node/pull/44), `549d103` | List a customer's existing subscriptions and show actual Name, access, reset, traffic, IP facts and native URLs | Reads require #43 joins; adds `bot_client_revisions`, backfill, revision triggers/index, native initialization changes and backup checks. Some nominally read-only group projection also updates its stored fingerprints | Remove the registry-dependent reads and persistent revision machinery. Start with native client list/detail, groups, statistics and IP APIs. Preserve useful projection/URL formatting only if it can wrap existing native logic without schema changes. A bot-side fingerprint is not a native monotonic revision |
| [#45](https://github.com/serbo26-lab/s-ui-node/pull/45), `2f3ec3c` | Apply an order using normal client operations, retain bot financial history, detect ambiguous outcomes and observe native delivery | Six new tables for grants, access policy, operations, attempts, effects and work; transactional grant engine, enforcement/revision triggers, lifecycle worker, propagation machinery and changes to existing edit/reset saves | Remove this bot-specific panel subsystem. Retain money, attempts and recovery in the bot database; reuse native edit/reset and reconciliation. Do not substitute a new paid command engine or second restriction policy for existing panel behavior. The stronger guarantees it implemented cannot simply be claimed after moving its journal |

### Schema and behavior inventory

The stack introduces 13 panel tables, in addition to indexes, triggers and
startup/backup behavior:

- #42: `bot_panel_identities`, `bot_integrations`, `bot_credentials`,
  `bot_group_profiles`, `bot_integration_groups`. It also adds a GORM index to
  `Client.Group`. Even an extra index violates the unchanged-schema criterion.
- #43: `bot_subscription_bindings`. It installs guards on both bindings and
  native `clients`, including identity replacement and retirement behavior.
- #44: `bot_client_revisions`. It backfills from bindings and observes many
  client-field changes through triggers. Reads still exclude an unenrolled
  client with otherwise valid `desc`.
- #45: `bot_credential_commands`, `bot_access_controls`,
  `bot_entitlement_operations`, `bot_entitlement_attempts`,
  `bot_entitlement_effects`, `bot_access_works`.

In #45, `bot_control_enforce` can force an ordinary native enable back to false.
`web.Server.Start` starts a new bot access worker. `service/client.go` changes
both `editbulk` and periodic reset from slice `Save` to an update helper. The
immediate reason for that change was interaction with the new binding INSERT
guards. Removing those guards removes that integration-specific justification.
Do not carry this change into native reset behavior automatically. Any
independent native defect requires its own reproducible issue and panel-owner
review, outside this bot integration stack.

The stack also extends native backup/restore schemas and integrity validation.
Those additions must disappear with the removed integration records; they are
not needed merely to read existing subscriptions. Native backup functionality
that already existed on panel main remains outside this reassessment.

## Existing API first

Paths below are relative to the configured native `<webPath>/apiv2` base. They
are current source capabilities, not newly designed endpoints.

| Need | Existing route and service | Use or remaining limitation |
| --- | --- | --- |
| Enumerate client identity and `desc` | `GET /clients` → `ClientService.GetAll` | Already available; reduced fields, no native pagination. Bound transport and filter in the bot. Do not invent missing fields as zero |
| Complete existing client | `GET /clients?id=…` → `ClientService.getById` | Already returns full client fields and native assignment/policy projections. Revalidate exact client identity and current TGID before disclosure or action |
| List existing group names | `GET /antiabuse/groups` → native `GroupNames` | Combines client groups, saved IP group rules and node group assignments. An unavailable native controller is not an empty catalog |
| Current group/default IP policy | `GET /antiabuse/settings` | Already exposes native configuration; use the existing policy semantics. Do not create a bot enforcement policy in the panel |
| Group-to-node assignments | `GET /nodes` and native group data | Existing read capability; inspect/filter only fields required by catalog presentation. This does not authorize bot infrastructure control |
| Per-client effective IP state | `GET /antiabuse/clients?ids=…` | Existing native projection, with bounded IDs. Verify exact response fields and freshness against the required screen before adding an API method |
| Client traffic history | `GET /stats?resource=…&tag=…&…` → `StatsService.GetStats` | Existing native history/downsampling. Establish the exact client resource/tag and freshness; do not build a parallel traffic collector |
| Current/lifetime traffic and reset state | Full `GET /clients?id=…` | Full cards expose `up/down`, `totalUp/totalDown`, `autoReset/resetDays/nextReset`. Reduced list does not contain all of these. Follow native total/reset semantics rather than mixing counters |
| Subscription public base and rendering settings | Native `GET /load`, `GET /settings`, `GetFinalSubURI` and subscription renderer | Existing building blocks. Verify authoritative HAPP/Clash formatting and public base; do not generate VPN protocol credentials or trust a request Host as a public endpoint |
| Create a native client | `POST /save`, `object=clients`, `action=new` or `addbulk` | Existing operation; native service prepares identity and node credentials where applicable. Local-only credential defaults still need source/API sufficiency review; do not invent them in the bot |
| Edit/renew/change group or access values | `POST /save`, `object=clients`, `action=edit` or `editbulk` | Existing operation. Commercial calculation stays in the bot; the native operation persists the agreed client fields. A full save is not a patch and provides no paid-order idempotency |
| Native traffic reset | `POST /resetTraffic`; selected-client reset behavior within native edit | The explicit route resets all clients, so it must not be used for one paid subscription. Reuse the native selected-client semantics if appropriate; do not add a different reset algorithm |
| Delete a native client | `POST /save`, native `del`/`delbulk` client actions | Existing operation. Restrict it to a permitted exact target; migration requires no deletion |
| Native change history | `GET /changes` | Existing generic audit history. It is not a unique immutable paid-order receipt or a reliable exactly-once oracle |

Native responses use `success/msg/obj`; HTTP 200 is insufficient to establish
success. Existing API tokens have their existing administrator scope. Keep the
token on the backend, use the configured API base, bound responses and timeouts,
and perform customer authorization in the bot. This is different from promising
panel-enforced tenant isolation. Independent least-privilege panel credentials
are not an existing guarantee and will not be added through new storage here.

`ConfigService.Save` already owns the native transaction, extension saves,
inbound updates, audit record and normal completion. Read the actual complete
card and preserve all unrelated values before a supported edit. In particular,
`preserveServerOwnedFields` treats zero `up` and zero `down` as an explicit reset
path. Missing counters cannot be treated as an ordinary partial update. The
existing `editbulk` path also deliberately restores Config/Links; do not assume
that behavior from a generic JSON merge or a different action.

An adapter can reuse these operations without a new panel schema. This does not
prove that a stale full save is safe against concurrent administrator changes.
Any narrow wrapper proposal must identify the exact native functionality it
exposes and preserve this normal save path. A new conditional mutation,
idempotency service or access-review engine is not merely API exposure and is
not authorized by this requirement.

## Owner and origin are different facts

Current ownership is obtained from the structured positive numeric `TGID` in
`desc`. Usernames and group names do not establish ownership. Validate marker
boundaries and reject contradictory duplicate identities rather than selecting
whichever token appears first. Preserve the existing client ID, exact Name,
credentials, expiry and subscription URL.

Bot origin answers a different question: whether this particular subscription
belongs to the service managed by the bot. Merely knowing that its TGID appears
in the bot's customer directory is insufficient. A known customer can also have
an independently created panel subscription.

The actual legacy `get_user_subscriptions` matches TGID without an origin gate.
The source therefore does not prove that a new TGID-only filter excludes manual
panel clients. `build_desc` emits `TGID` and `PLAN`, with optional `TEST` and
period markers. `build_manual_desc` can also emit TGID and PLAN, plus `MANUAL=1`
and a manual record reference. There is no unforgeable creation-origin column
in the native client model. Do not claim that a name prefix, group, period
marker or the absence of `MANUAL=1` proves a historical creation event.

### Migration using existing bot data, without panel enrollment

The service migration already requires importing the old bot's customers,
payments, trials and relevant history. Use that existing per-subscription
evidence during automatic import, rather than requiring an operator to register
clients one by one in S-UI:

1. Read the unchanged panel copy through its existing API. Parse current owner
   and commercial metadata without writing to the client.
2. Read legacy bot evidence from its own source databases: payment client IDs,
   successful application result client names, trial issuance/claim records,
   and applicable explicit legacy subscription records. A paid invoice with no
   applied result does not by itself prove client creation. Preserve its
   unresolved financial obligation separately.
3. Match exact per-subscription evidence to the current native identity and
   owner. Do not match all clients of a known TGID, all members of a tariff
   group, or a reused numeric client ID without supporting identity evidence.
4. Preserve source evidence and any review outcome in the imported bot records.
   A derived local index/cache is not another panel registry or a replacement
   owner authority: current `desc` is checked again for reads and actions.
5. Show proven bot-origin subscriptions automatically. Do not enroll unrelated
   panel clients just because their TGID is known. Missing or contradictory
   provenance is reported in migration reconciliation, not silently rewritten,
   claimed or discarded as irrelevant history.

Legacy manual subscriptions issued through the old bot and independently
created panel clients must not be conflated. The former have explicit legacy
history that must be preserved; deleting that old menu does not authorize
deleting existing access. Whether such a record belongs in the customer-facing
list must follow its actual prior service relationship and the agreed migration
scope, not a blanket rule that discards every `MANUAL=1` record.

New bot-created subscriptions are recorded in the same bot commercial/issuance
history when the native create result is known. Continue the agreed existing
description markers. Do not add a migration marker, synthetic payment,
mandatory panel binding or per-client setup step.

### Limit when only the panel database is available

If the acceptance input literally consists only of S-UI, with no source bot
history and no distinguishing origin marker, strict historical origin cannot
always be determined. Consider these invented records:

| Client | Description | Actual origin not recorded in S-UI |
| --- | --- | --- |
| `example-a` | `TGID=100 PLAN=sample_demo` | Created by the old bot |
| `example-b` | `TGID=100 PLAN=sample_demo` | Created manually with the same markers |

An algorithm reading those fields cannot recover an origin fact that was not
recorded. Names may be arbitrary and payment history is absent from this input.
A native `changes` history may help an investigation when present, but may be
purged and has no enforced bot-origin invariant. It cannot be a universal gate.

For ordinary manually created records containing only TGID, a structural
bot-marker check can exclude them. Treating the complete marker pattern as a
trusted origin convention is a weaker policy, not proof for all historical
clients. That exception is not adopted here. The exact-copy rehearsal must
measure available provenance and unresolved cases before compatibility is
claimed. No manual registration or client rewrite is prescribed as the default
way to make the criterion pass.

## Guarantees under an unchanged panel

| Guarantee | Achievable with existing operations and bot storage? | Limitation |
| --- | --- | --- |
| Preserve client schema, ID, Name, credentials and URLs during import | Yes as an implementation requirement | Bot import writes only its own database; the actual-copy rehearsal is still pending |
| Resolve current owner without a panel binding table | Yes for unambiguous structured TGID | Conflicting/missing current identity requires explicit handling, not guessing |
| Exclude every possible manual client from panel data alone | No | Indistinguishable historical origin cannot be reconstructed |
| Durable order terms, payment verification and notification deduplication | Yes in the bot database | They must not be confused with proof of a panel-side effect |
| Serialize this bot's own mutations | Yes in the bot database | It does not lock the panel UI, another integration or native jobs |
| Exactly-once additive renewal across crashes and lost replies | Not as a universal guarantee | The native client update and bot receipt are separate transactions; existing API has no durable unique order-result record |
| Strong monotonic revision/ABA detection and stale-write exclusion across all writers | No with the present API | A read fingerprint is a snapshot, not an atomic compare-and-write or native monotonic fence |
| Restore panel and bot histories from different points without ambiguity | No as a universal guarantee | A bot-only journal cannot establish which unrecorded panel effect survived restore |
| Prove why an existing `enable=false` was set | Not from the flag alone | It can reflect expiry, quota, an operator or native enforcement; no new bot restriction registry will be inserted into the panel |
| Confirm current native desired state | Yes by readback of actual fields | Matching fields do not prove which historical order caused them |
| Confirm complete local/remote physical delivery | Only to the extent existing native status proves it | Existing per-node generations/status are useful but are not an order receipt; missing coverage must remain unknown |

For example, after a renewal request the connection can fail with either no
commit or a completed commit. A later client read can also include another
administrator's edit or a restore. Storing a before/target snapshot and a claim
in the bot is useful, but cannot make these separate stores atomic. A fixed
absolute target can make some retries harmless under defined assumptions; it
does not prove exactly-once execution across concurrent changes or resets.

Do not repurpose `desc`, Name, a credential field, the native changes log or
another existing column as a hidden paid-operation journal. That would change
native client data/semantics and only disguise the same architectural exception.
Under current constraints, ambiguous paid application must remain visible for
reconciliation; automatic recovery must not assert facts it cannot establish.
No additional panel guarantee is silently accepted as a prerequisite.

## Revised acceptance and implementation order

1. Keep #41–#45 and dependent #76 out of merge/deployment. Preserve them as
   evidence of the rejected design; do not quietly merge their storage or reset
   changes into a narrower-looking PR. Their remote states are unchanged by this
   review.
2. Replace the bot's assumed integration contract with the native API inventory
   above. Remove dependence on enrollment, opaque panel profile/subscription
   IDs, native revision tables and paid-command lookup. Keep only applicable
   shared transport, validation, rendering and bot financial-domain components.
3. Inventory the actual existing bot provenance on private isolated copies.
   Produce counts for proven bot subscriptions, independent manual clients and
   unresolved cases. No production client writes or registration are allowed.
4. Rehearse a copied current panel database and automatically imported bot data.
   Capture `sqlite_master` objects including tables, columns, indexes, views and
   triggers, plus logical client records before/after. Startup and first reads
   must add no objects and require no writes to client metadata. Account for
   ordinary native traffic jobs separately from integration-induced changes.
5. Verify existing API client list/detail and the owner/origin cases: several
   subscriptions for one TGID, trial/converted trial, expired/disabled clients,
   hidden/deleted tariffs, changed/removed username, TGID-only manual client,
   copied marker pattern, conflicting evidence and numeric ID reuse. Count and
   report every excluded/unresolved existing record.
6. Implement ordinary renewal using only approved client fields and native
   operations. Verify preservation of unrelated identity, links, assignments,
   quota/reset state and native enforcement behavior. Journal the bot's attempt
   and money separately. Treat crash/timeout ambiguity honestly; do not add a new
   panel subsystem to satisfy an unachievable guarantee.
7. Propose a separate minimal panel API PR only for each verified missing
   exposure of an existing native capability. State its service call, request
   fields, normal behavior and absence of schema/startup/reset changes. Keep
   every panel PR unmerged and undeployed for panel-owner handling.

This review establishes the architectural mismatch and correction boundary.
It does not establish a successful actual-copy rehearsal or a completed
commercial flow. Source and current documentation must remain explicit about
those outstanding acceptance items.
