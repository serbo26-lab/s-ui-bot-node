# New trial access

Status: first issuance and read routing are connected in the candidate.
The complete F19 lifecycle and live acceptance remain outstanding.

## First issuance

Opening the entry is read-only. Only **Get trial** on a current screen creates
access. Refresh and menu rendering never reserve or create a client.
The current actor, known customer and enabled feature are checked before the
bot reservation and native request claim.

Any native client with the numeric TGID in `desc` blocks issuance, including
disabled, expired, old TEST and unmatched PLAN clients. Failed, malformed or
duplicate-ID observations never prove absence. Paid membership is narrower and
must not supply this eligibility test. Old trials/history are not imported.

R01 selects the lowest positive absolute RUB price among enabled public periods,
before discounts. Ties follow offer order/key, then period order/key. A broken
mapping for the cheapest period is unavailable, rather than a silent upgrade to
a different basis. The native group is rechecked and must contain whole-node
assignments, where the panel implements credential generation.

Duration is independent, initially ten days. Quota and reset terms follow the
winning period. A neutral `sub_` name contains 128 random bits, without tariff,
trial type or TGID. The panel generates credentials and subscription content.

## Mutation and recovery

The adapter uses the existing form `POST apiv2/save`, `object=clients`,
`action=new`, JSON `data`. Empty credentials are intentional. This request is
never a partial edit. The normal native client service owns group inheritance,
generation, enforcement and resets. No panel schema or behavior changes.

Bot migration 38 adds settings and grant attempts only to the bot database.
`BEGIN IMMEDIATE` retains the source and target; a conditional claim precedes
the single native request. Sibling clicks share that grant. A claimed request
is never resent after timeout, rejected envelope or interruption.

Before a request is claimed, an explicit issuance action may refresh changed
basis/settings or an expired reservation. It preserves the same grant and Name,
rechecks native absence and the current group, and conditionally replaces only
the unstarted target. The claim compares that exact source and target; a stale
sibling cannot send an earlier payload. Started requests remain immutable.

Readback correlates exact Name, ID, desc and target fields. Traffic can advance
before observation; recovery does not reset it. Missing/conflicting evidence
remains `recovery`. Its button performs native reads and saves the bot receipt
only. History survives native deletion and does not authorize another grant.

There is no native conditional create against a prior TGID observation, durable
operation ID or transaction spanning both databases. The bot serializes its own
requests but cannot atomically exclude a concurrent manual creation. Current
state is not proof of unique historical causation. These limits do not authorize
a registry or DDL in the panel.

## Shared reads and UI

New trial access requires its issued bot grant and current matching native
ID, exact Name and desc. Old TEST clients are not adopted. Owner/name/type
changes invalidate old cards. Paid membership remains based on current markers,
including suitable manual clients, without any grant-history requirement.

Paid and new trial access share the existing card and arrows. Trial type is
explicit. The administrative directory reads actual new grants: genuinely empty
history differs from an unavailable native observation. Enable/expiry report
current access; native depletion/reset remain panel responsibilities. SQL owns
all copy and preserves existing, empty or deleted values. Keyboard rebuilding
uses current eligibility; old entries are checked again before issuance.

## Remaining work

F19 still needs administrator settings/editor, repeat eligibility using actual
finish history, retention/protected-order cleanup, in-place paid conversion and
immediate basis updates. The initial path never grants a repeat merely because
the native client disappeared. Stored settings do not establish lifecycle wiring.

Installed group routes and credential generation must pass native conformance.
Actual dedicated Telegram/API tests must cover first grant, repeated/concurrent
actions, uncertain outcomes, restart and ownership changes. HAPP conformance is
the separate F14 dependency. Local fixtures are not live acceptance evidence.
