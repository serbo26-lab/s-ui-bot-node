# Administrative user directory: next scenario

[English](user-directory-plan.md) | [Русский](user-directory-plan.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Dedicated-bot acceptance](#topic-1)
1. [Existing components](#topic-2)
1. [Connected scenario](#topic-3)
1. [Verification boundary](#topic-4)
<!-- /contents -->

> Historical plan for `93668c9`. Pending steps describe that revision. See the [current directory](user-directory.md), [trial source](new-trials.md) and [function register](acceptance.md).

F22 routing is connected. All/search/profile acceptance has been exercised on
the dedicated stand; complete Active acceptance remains pending.
It follows the agreed functional requirements, section 7.6. It is independent
of the direct-message delivery PR and must remain on its own branch.

While that PR's CI ran, the existing directory query gained an optional validated
TGID selection. It intersects eligibility with known identities in the same SQL
snapshot as the count and keyset page. An empty selection means no eligible
users; no selection means all known users. One bound JSON parameter avoids
SQLite placeholder limits and duplicate rows for a large native observation.
Nine focused selection/pagination/validation cases passed. No panel or trial
source, administrative route or new schema is connected by this query change.

The next read component shares native validation/marker recognition through
`PaidSubscriptions.list_all`, then intersects paid and new-trial eligibility
with the known-user registry. Paid eligibility uses enable/expiry, including
native delayed-start terms, and never compares current traffic with volume.
All mode stays available without panel/trial services. Active mode requires
both observations: an absent new-trial reader is explicit unavailability,
not an invented empty trial population or a partial paid-only result.

The new-trial reader is an input boundary, not a second registry or a trial
implementation. No new-trial runtime source is connected yet. Twenty-eight
directly affected read/access cases passed, including existing owned-subscription
reads. The All/search/profile route is connected, and 35 composed/navigation/
shared-profile cases passed. Complete Active and live acceptance remain
outstanding; F22 must not be reported as a completed function from this evidence.

<a id="topic-1"></a>

## Dedicated-bot acceptance

Code revision `93668c9` passed 2,623 Linux CI cases at 95% coverage, both
required checks and Sonar with zero unresolved findings and an OK gate.
The dedicated Telegram bot then exercised these boundaries:

- Active showed explicit unavailability rather than a false zero count.
- All displayed 28 known identities over three ten-row pages, including an
  administrator and an identity without a username.
- Opening the shared profile from page two and returning restored the exact
  mode, query, cursor and page in the same inline message.
- An outstanding search survived an actual bot-service restart. Invalid zero
  input retained the prompt; exact positive TGID and case-insensitive username
  searches returned the expected identity.
- A username shared by two synthetic identities displayed both TGIDs and an
  explicit ambiguity warning. No first-match selection was made.
- Renaming and removing a synthetic identity's username changed the refreshed
  shared profile without changing TGID or first-seen data. Restoring it and
  returning preserved the exact search context.
- Cancelling search restored its source; clearing it restored the first All
  page. Repeated reads preserved every native client value and the panel schema.

Only lookup-only fixtures were added to the isolated bot database; none received
messages. The new-trial source, complete Active mode and the remaining profile
projections are not covered by this acceptance. F22 remains Connected.

<a id="topic-2"></a>

## Existing components

- `CustomerRepository.directory` already supplies exact TGID/username lookup,
  case-insensitive stored names, counts, ten-row keyset pages and ordering by
  last bot interaction descending, then TGID ascending.
- The customer registry is the set of users known to the bot. It includes
  administrators and unreachable users. Do not replace it with all panel
  clients or fabricate customer identities from subscription ownership.
- Native client summaries and the catalog's exact commercial marker resolver
  already supply paid ownership and enable/expiry observations. Read them
  through the native API; do not introduce panel storage or a new method.
- `ProfileController` is already shared with support. Extend its source-restore
  delegation for directory navigation, not a second profile implementation.

<a id="topic-3"></a>

## Connected scenario

Open the administrative user entry with Active selected by default. Allow All
and exact search, show the result count, and retain ten-row pages. Each row
shows username and TGID, or TGID alone. Opening a profile and returning must
restore the exact mode, query and page. Ambiguous usernames show every matching
identity with a warning to verify TGID; no first-match assumption is allowed.

All mode reads the bot registry and does not require the panel. Active mode is
the intersection of that registry with users having at least one current paid
or new-system trial access. Its paid status is enable and unexpired/unlimited
expiry, not a traffic-volume test. Delayed native expiry requires the same
careful interpretation as the existing subscription card. Do not use last bot
interaction as proof of VPN access.

The new trial lifecycle is not implemented yet. Do not import old trial
eligibility/accesses to fill this gap or claim complete Active acceptance before
the agreed new-trial source is integrated. Missing source observations are
explicitly unavailable, never a successful empty list or a guessed zero.

<a id="topic-4"></a>

## Verification boundary

Test exact/ambiguous/changed/removed usernames, positive TGID, administrators,
unknown identities, active/inactive finite and unlimited paid access, exhausted
traffic with valid paid expiry, and later new-system trials. Verify full
pagination, refresh, original profile return, revoked administrator access,
panel failure/recovery and restart through the dedicated Telegram bot. Preserve
all native client values and schema. The profile's remaining commercial,
financial, referral and restriction projections remain F21 work, not new
features invented for this directory.
