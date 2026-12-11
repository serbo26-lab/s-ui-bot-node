# Interface prototype

The prototype uses the dedicated test bot only. It displays synthetic offers,
subscriptions and invoice previews. It has no panel client, payment-provider
credentials, commercial mutations or access issuance. Only configured
administrators can interact with it during acceptance.

The same view model renders as a compact native HTML widget or an ordinary
message. SQL supplies all visible text. Widgets receive bounded JSON state,
and the template writes copy through `textContent`, never raw HTML. FAQ and
support demonstrate native Rich Messages. A text-view button remains available
for unsupported clients. API rejection of a widget falls back to the text card.

Copying a URL uses the native copy button when it fits Telegram's 256 UTF-16
unit limit. The complete URL is always available as code text. A long link must
remain available even when native copy cannot represent it.

## Acceptance

- Confirm `/start` and `/menu`, menu ordering and admin visibility.
- Open a tariff; tap both periods; confirm each shows the matching preview.
- Open a subscription, its links and FAQ; confirm return restores the source.
- Open FAQ from the menu and confirm a different return target.
- Check widget, text fallback, Rich Messages and copy in Android and Desktop.
- Repeat with dark theme and increased text size; record the client versions.
- Verify foreign TGIDs and forged callbacks cannot invoke prototype actions.
- Restart the service and confirm SQL text edits remain in place.

Only API acceptance and automated behavior tests can be recorded by the agent
without the owner's client interaction. Visual acceptance must be explicitly
recorded; a successfully sent widget is not proof of correct rendering on all
Telegram clients.
