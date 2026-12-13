# Menu and action policy

The feature policy defines eight ordered user-menu entries and two independent
new-action controls: renewal and tariff change. Administrator access is defined
only by the configured numeric identities and has no visibility switch. A policy
value grants no user role, subscription ownership or payment authorization.

Migration 24 stores nine initially enabled controls. Information uses its existing
`information_settings.enabled` value and preserves the independently configured
feedback option. It never has a second row in the new flags table. Trial and proxy
features will use this same policy when their application flows are connected;
they must not introduce their own duplicate switches.

## Scope of a disabled control

For subscriptions, profile, support and FAQ, disabling the root entry hides that
entry and rejects obsolete root-menu requests. Existing explicit contextual
routes remain available after their normal ownership/state checks. Examples are
an existing ticket opened from its notice, a subscription opened from its reminder
and an assigned instruction opened from its subscription.

Trial, purchase, renewal and tariff change controls govern starting new actions.
Proxy and information controls govern access to their complete sections. An old
or contextual entry does not override those disabled controls. Turning off
purchase does not turn off renewal or tariff change. None of these configuration
changes cancels existing invoices, removes access, suppresses confirmed-payment
processing or deletes history. Application code must enforce the policy at each
actual entry/order boundary without using it to reject existing obligations.

## Revision and persistence

Reads use a single SQLite snapshot. The expected revision includes both the local
policy revision and the existing information collection revision. Changes through
either administrative information controls or the future unified menu card
invalidate a stale policy preview. Feedback is read from its current source when
changing information visibility and is never reverted by an old menu proposal.
This conservative revision also invalidates a preview after information-link edits.

Explicit boolean writes run under `BEGIN IMMEDIATE`; no-op targets do not advance
the revision. Missing configuration fails closed instead of restoring defaults at
read time. Transaction-local operations allow a future confirmed form to commit
its receipt atomically with the flag change. Restart and migration preserve every
explicit choice. No policy read or write calls Telegram, the panel or a payment
provider.

## Delivery state

This domain does not yet replace runtime root-route guards, expose the unified
administrative card or refresh delivered reply keyboards. Those are required
adapter work, including event/periodic refresh and deduplicated delivery. Existing
information behavior continues to use its original switch. This PR claims no
completed new-order, proxy, trial or notification scenario; the full payment and
entitlement boundaries remain separate work.
