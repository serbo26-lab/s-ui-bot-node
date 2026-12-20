# Administrative customer profile

[English](customer-profile.md) | [Русский](customer-profile.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

The local profile and support entry were verified on the dedicated test bot. The first verification covered the shared profile boundary. See [acceptance](acceptance.md) for the separate payment, access, referral and bot-restriction results.

`ProfileRepository.read(telegram_id)` reads the existing customer registry and
support counts in one local read transaction. It creates neither a customer nor
a panel binding. Historical ticket owners without a registry row remain valid
targets; their identity attributes and first-registration date are unknown.
Current registry identity takes precedence over ticket-time usernames. Missing
sources raise a failure rather than becoming an empty profile or zero counts.

The Telegram renderer obtains all copy, labels and date formats from SQL. It
uses the common rich template renderer, timezone formatter and clickable TGID
helper. Product values are literal text; no HTML/Markdown interpretation of
names or usernames is introduced. Native entity offsets remain UTF-16.

The support entry rereads the actual ticket by its stored identifier and uses
its owner TGID. A callback argument cannot choose another customer. Both the
stored administrative view role and current administrator permission are
required. An administrator viewing their own customer-scoped ticket receives no
administrative profile entry. Refresh and restoration recheck current rights.

The parent is the precise persisted history context, including its presentation,
page, directory filter, search and cursor. Profile Refresh preserves that parent.
Back reuses the existing support restoration path. Shared screen receipts hold
ordinary companions until the compact profile is positively acknowledged; there
is no second history renderer or profile-specific cleanup implementation.

The profile's ticket action opens the existing support directory with a typed
`owner_id` constraint. It does not issue numeric search, which deliberately
matches either a ticket number or TGID in the general search interface. This
constraint intersects every filter, query and page. Non-administrators cannot
choose another owner. Search, clearing search and filter changes retain it.
Back from that directory restores the same shared profile, whose own parent
still leads to the originating ticket.

The current candidate adds the projections described below. Last Telegram
interaction never determines VPN eligibility.

## Verification

Runtime `cce2e2b` passed all 888 CI tests at 95% coverage, SonarCloud, an OK gate
and zero unresolved findings before deployment. Focused compatibility passed
83 cases, final profile/owner cases passed 25, and seven selected transition
cases passed after the control-builder refactor. Tests cover current identity
changes/removal, unknown historical dates, literal names, typed owner scope,
cross-owner denial, paging/search, closed tickets, ordinary history, role loss,
reconstructed dispatch and exact Back behavior.

A dedicated API/Desktop rehearsal opened the actual synthetic ticket owner in
the shared profile. The profile survived a real restart; Refresh and the ticket
action retained the target and exact history parent. The typed owner directory
returned to the profile, then to the original completed history with its source
filter/query. Existing message rows and FAQ were preserved; viewing the unknown
historical owner did not register a customer. Deployment and controlled restart
had zero automatic restarts; the test panel was unchanged. This validates the
local profile entry, not unimplemented commercial projections or mobile use.

The private profile now reads first registration, earned discount and invitations
from the customer registry and referral evidence. The personal deep link uses
the bot username returned by Telegram. There is no guessed handle. A registered
customer may bind later with the first accepted referral payload. The current
profile and staff history read one ordered financial projection per page.
Staff totals count verified gross payments separately from executed orders.
Staff can return from a shared profile to the exact payment record. Refreshing
an order signals the configured transaction reconciler. It never sends another
invoice. Sales → Referrals reviews changes against the saved policy revision.

### Current candidate

The shared staff profile shows verified gross receipts, fulfillment counts,
qualified and invited people, current discount and an evidenced referrer.
The native summary reuses paid marker recognition, the current genuine grant
and the Active directory's enable and expiry rules. It lists three active
cards at a time in descending creation order. It also shows up to five recent
distinct plans including inactive evidence. An unavailable observation leaves
the local identity, support and payment history usable. No subscription URLs
or private account configuration are sent to a staff card.

The message action pins the numeric recipient from the stored profile and
enters the ordinary direct-message draft at the text step. Confirm the preview
to send. Back restores the source profile. Private referral history pages
through all known invitations in sets of ten.
