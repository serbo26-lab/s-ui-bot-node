# Administrative user directory: next scenario

F22 routing is connected; complete live acceptance is still pending.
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

## Verification boundary

Test exact/ambiguous/changed/removed usernames, positive TGID, administrators,
unknown identities, active/inactive finite and unlimited paid access, exhausted
traffic with valid paid expiry, and later new-system trials. Verify full
pagination, refresh, original profile return, revoked administrator access,
panel failure/recovery and restart through the dedicated Telegram bot. Preserve
all native client values and schema. The profile's remaining commercial,
financial, referral and restriction projections remain F21 work, not new
features invented for this directory.
