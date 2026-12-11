# Interface prototype

The prototype uses the dedicated test bot only. It displays synthetic offers,
subscriptions and invoice previews. It has no panel client, payment-provider
credentials, commercial mutations or access issuance. Only configured
administrators can interact with it during acceptance.

The same view model renders as a native Rich Message or an ordinary message.
SQL supplies all visible text. Cards use native headings, paragraphs, formatted
fields and action buttons. FAQ and support use the same presentation primitives.
An explicit text-view button remains available, and API rejection of a rich
card falls back to the full text card.

The first live probe returned `INPUT_MEDIA_WIDGET_NOT_ALLOWED` from `sendWidget`.
Telegram's maintainer confirms ordinary bots cannot currently send widgets:
https://github.com/tdlib/telegram-bot-api/issues/947. Unsupported widget code was
removed before merging this PR. Native `sendRichMessage` succeeded for the same
bot and recipient and its heading/body rendered in Telegram Desktop.

Copying a URL uses the native copy button when it fits Telegram's 256 UTF-16
unit limit. The complete URL is always available as code text. A long link must
remain available even when native copy cannot represent it.

## Acceptance

- Confirm `/start` and `/menu`, menu ordering and admin visibility.
- Open a tariff; tap both periods; confirm each shows the matching preview.
- Open a subscription, its links and FAQ; confirm return restores the source.
- Open FAQ from the menu and confirm a different return target.
- Check native cards, text fallback, Rich Messages and copy in Android and Desktop.
- Repeat with dark theme and increased text size; record the client versions.
- Verify foreign TGIDs and forged callbacks cannot invoke prototype actions.
- Restart the service and confirm SQL text edits remain in place.

Only API acceptance and automated behavior tests can be recorded by the agent
without the owner's client interaction. Visual acceptance must be explicitly
recorded; a successfully sent message is not proof of correct rendering on all
Telegram clients.
