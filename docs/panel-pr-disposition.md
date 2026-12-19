# Final disposition of the rejected panel integration

[English](panel-pr-disposition.md) | [Русский](panel-pr-disposition.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Decisions](#topic-1)
1. [Existing API, not replacement endpoints](#topic-2)
1. [What remains](#topic-3)
<!-- /contents -->

Recorded on 2026-12-15 against panel main `1104c59` and bot main `13cffa3`.
All six PR states below were checked through the hosting API after closure.
None was merged or deployed by this work. Branches remain historical evidence;
they are not an integration target.

The [source reassessment](panel-api-reassessment.md) records each proposal's
schema/behavior changes and the native operation inventory. The current review
confirmed the same panel main and unchanged reviewed heads, rather than auditing
the complete old stack again. This architecture/disposition step ran no tests.

<a id="topic-1"></a>

## Decisions

| PR | Reviewed head | Final state | Replacement or reason no replacement is needed |
| --- | --- | --- | --- |
| [Panel #41](https://github.com/serbo26-lab/s-ui-node/pull/41) | `603cbf5` | Closed, not merged | The incompatible contract is withdrawn. The bot's [native contract](panel-contract.md) inventories existing operations and limits |
| [Panel #42](https://github.com/serbo26-lab/s-ui-node/pull/42) | `842fd2e` | Closed, not merged | Existing Token authentication and native group/node/IP reads suffice. Bot PR [#78](https://github.com/serbo26-lab/s-ui-bot-node/pull/78) uses exact names and bot-owned observations; no panel profiles, enrollment or new index |
| [Panel #43](https://github.com/serbo26-lab/s-ui-node/pull/43) | `bc2fbd5` | Closed, not merged | Existing desc supplies current TGID and commercial markers. Bot PRs [#77](https://github.com/serbo26-lab/s-ui-bot-node/pull/77) and [#79](https://github.com/serbo26-lab/s-ui-bot-node/pull/79) accept matching manual clients without panel registration |
| [Panel #44](https://github.com/serbo26-lab/s-ui-node/pull/44) | `549d103` | Closed, not merged | Native client list/detail, IP and statistics routes are the read surface. No binding joins, persistent client revisions or revision triggers |
| [Panel #45](https://github.com/serbo26-lab/s-ui-node/pull/45) | `2f3ec3c` | Closed, not merged | Use normal native client saves and existing selected-client reset semantics. Bot paid application/recovery remains to be implemented; no grant journal, access worker, second enforcement policy or reset/save behavior change in the panel |
| [Bot #76](https://github.com/serbo26-lab/s-ui-bot-node/pull/76) | `eb210b4` | Closed, not merged | This draft depends on the rejected command/revision contract. Its unaccepted application migration was not deployed. Native paid application needs a separate bot implementation; historical order compatibility is retained by bot PR #78 |

Each PR contains an English closure explanation and links to the reassessment,
current contract and relevant accepted bot read replacements. Native reads are
not presented as a completed replacement for paid writes or full migration.

<a id="topic-2"></a>

## Existing API, not replacement endpoints

Panel main already registers native `GET clients`, exact client detail, nodes,
group/IP reads, statistics, settings and normal `POST save` client operations.
`api/apiV2Handler.go`, `api/ip_control.go` and the existing service logic are
the source boundary. No new endpoint is justified solely to replace these closed
proposals. No new panel PR is created for that purpose.

This does not claim that every future application scenario has passed installed
conformance. If a concrete scenario demonstrates missing exposure of an existing
panel capability, record that native capability and prepare a minimal PR calling
its normal service logic. Do not revive the rejected registries or obtain stronger
distributed guarantees through new panel behavior. Panel PRs remain unmerged and
undeployed by this agent.

<a id="topic-3"></a>

## What remains

> Historical requirements on 2026-12-15. Consult [current installation](install.md) and [the panel contract](panel-contract.md) before diagnosing a different build.

The dedicated installed panel currently returns redirects for the configured
native group/IP paths, although those paths exist in current panel main. Client
list/detail and node reads were observed successfully. This is an installed
conformance issue, not evidence that a new registry or duplicate endpoint is
needed. Resolve it through the authorized panel-owner process without following
redirects with credentials or weakening the bot adapter.

The next acceptance is an isolated unchanged-database rehearsal: import existing
bot catalog data, recognize paid desc markers including matching manual clients,
exclude unmatched/old TEST records, compare schema/client identity before and
after reads, and require no per-client registration. Native paid writes and their
ambiguous recovery are later scenario work. Historical proposed SDK files still
present in the bot repository are not runtime authorization or an accepted API;
runtime configuration rejects their old root and uses the native client.
