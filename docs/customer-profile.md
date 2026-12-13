# Administrative customer profile

Status: local profile and support entry under implementation. This is the shared
profile boundary, not acceptance of the complete commercial customer profile.
Payment, access, referral and bot-restriction sections remain required.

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

The current profile explicitly states that subscription, payment, referral and
bot-restriction projections are not connected. It does not invent active access,
financial zeroes, discounts or ban state. Completion still requires those
domain modules, the panel's verified owner-filtered access API, profile entries
from the real customer/payment registries, and the agreed actions. Last Telegram
interaction is never used to infer active VPN access. No legacy panel endpoints,
panel database, SSH or credentials are used by this feature.
