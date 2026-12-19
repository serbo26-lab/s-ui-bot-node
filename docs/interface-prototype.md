# Dedicated test runtime and historical prototype evidence

[English](interface-prototype.md) | [Русский](interface-prototype.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Acceptance](#topic-1)
1. [Recorded verification, 2026-12-12](#topic-2)
1. [Shared input rehearsal](#topic-3)
<!-- /contents -->

Use [the service guide](service.md) for current startup. Both entry points can
perform real writes. The old demonstration and visual observations below are
historical. Only the test suite retains the sample card implementation.

The interface runtime is restricted to the designated test bot. It composes
application feature modules against an isolated bot database and an optional
native panel API. Current acceptance boundaries are
tracked in [the acceptance register](acceptance.md); a visible screen does not
establish a complete commercial workflow.

By default, only configured administrators can interact with this test runtime.
The optional `telegram.test_users` allowlist admits explicit ordinary customers
without administrative rights. It accepts positive numeric Telegram IDs only.
For example, `administrators = [1001]` and `test_users = [1002]` keep the second
participant out of administrative menus, callbacks and profile operations.
Customer intake, navigation, support and menu delivery share this actor policy;
administrative authorization continues to use `administrators` alone.
This setting does not enable public unrestricted testing or bypass the expected
test-bot identity and webhook checks. It does not configure production access.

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

<a id="topic-1"></a>

## Acceptance

- Confirm `/start` and `/menu`, menu ordering and admin visibility.
- Open a tariff; tap both periods; confirm each shows the matching preview.
- Open a subscription, its links and FAQ; confirm return restores the source.
- Open FAQ from the menu and confirm a different return target.
- Check native cards, text fallback, Rich Messages and copy in Android and Desktop.
- Repeat with dark theme and increased text size; record the client versions.
- Verify foreign TGIDs and forged callbacks cannot invoke prototype actions.
- Restart the service and confirm SQL text edits remain in place.

Visual acceptance is recorded separately from API acceptance. A successfully
sent message is not proof of correct rendering on all Telegram clients.

<a id="topic-2"></a>

## Recorded verification, 2026-12-12

Runtime revision: `410a5a764ed21eb0fae7162fb09a04e5ed200e13`.
Client: Telegram Desktop 7.5.2, Windows, light theme, default text size.
The dedicated test bot and synthetic content were used throughout.

| Check | Evidence |
| --- | --- |
| Start and menu | `/start` returns SQL-backed copy and the agreed menu order |
| Administrative entry | The fifth keyboard row is reachable by scrolling the keyboard |
| Native offer card | Heading, description, fields and two equal period actions render |
| Period selection | 30 days shows RUB 100; 365 days shows RUB 1,100 |
| Subscription and links | Card opens the complete synthetic URL and native copy control |
| Native copy | Desktop displays its successful clipboard-copy notification |
| Contextual help | Help opened from a subscription returns to that subscription |
| Text view | Ordinary message retains fields and both subscription actions |
| Restart | SQL edit survives service restart and a later seed attempt |
| Isolation | Test panel PID/binary unchanged; no production bot or token used |
| Runtime | Service active, zero automatic restarts, no error-priority journal entries |

The 32 automated cases additionally cover both help return targets, foreign
actors, forged chats, unknown actions, API rejection fallback, long links,
unavailable deletion, webhook ownership and wrong test-bot identity. Statement
and branch coverage are 100% on this revision.

Dark theme was also inspected on the same runtime revision: native subscription
and help cards, ordinary text and keyboard controls remained readable. The
original light theme was restored after the check.

Android/iOS and enlarged text remain unverified. Close/delete is
covered by automated tests, not by desktop interaction. Shared content delivery
now preserves edited FAQ/help and welcome entities. Plain documents use native
Rich Messages; formatted or long documents use ordinary entity messages to
avoid a lossy format conversion. Live revision `e139bf2` accepted a SQL FAQ edit
with bold text, a URL entity and a Python code block; Desktop rendered all of
them and retained the contextual return button. The temporary SQL edit was
restored using revision checks. Trial, profile,
proxy and administration are explicitly labelled demonstrations. No real
customer, payment or technical access operation is implemented by this PR.

Before testing, the dedicated bot still had topics enabled from earlier lab
work. Its `has_topics_enabled` setting was explicitly disabled for this
single-chat prototype. No production bot setting was inspected or changed.

<a id="topic-3"></a>

## Shared input rehearsal

Runtime `d77e00c` on the dedicated test host was checked with Telegram Desktop
7.5.2, light theme and default text size. `/admin` opened the existing FAQ
editor. The body action created a durable input context with a real positive
Update ID. After a service restart, a synthetic answer populated the same
unpublished preview. Cancel restored the original management card. SQL checks
confirmed that the draft was cancelled, no current input remained and published
FAQ text/revision were unchanged. The test panel process stayed unchanged;
the bot remained active with zero automatic restarts. No production resources
or credentials were used. This does not close mobile/display acceptance.
