# Handling support conversations

[English](operator.md) | [Русский](operator.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Find the right ticket](#topic-1)
1. [Choose a public reply or a private note](#topic-2)
1. [Send and verify](#topic-3)
1. [Close or escalate](#topic-4)
<!-- /contents -->

Support is a responsibility of a configured Telegram administrator. There is no narrower operator role. Assign that access only to trusted staff who can also hold the other administrative permissions. Work in the bot's private chat. A test participant or the owner of a ticket has no staff privileges.

<a id="topic-1"></a>

## Find the right ticket

1. Open `/admin` → **Обращения**. Work through **Ждут поддержки**, then check **Ждут клиента** and **Закрытые**. **Все** includes all statuses. Each button shows the status, ticket number, customer and unread count when present. Open the ticket to read the subject and see timestamps. Pages contain up to ten rows. Refresh if an expected message is missing.
2. **Найти** takes 1–128 characters. Use `#12` or `№12` for a ticket only. A bare number can also match a Telegram user ID. Use an exact username with `@`, or words from the subject. Message bodies are outside this search. The status filter still applies. Use **Сбросить поиск** and **Все** if needed.
3. Check the owner ID before acting. From the shared profile, opening support filters all pages to that owner. Returning restores the source ticket and search. A historical owner can lack a registration date.
4. Open **К последним сообщениям**. Read **‹ Раньше** when needed. A page starts with up to 12 visible entries and can be shorter for long content. If a page cannot be rendered as a card, the bot can send the entries and attachments separately, with the controls below them. A failed display is not proof the sender needs to resend.

<a id="topic-2"></a>

## Choose a public reply or a private note

| Control | Who sees it | Effect |
| --- | --- | --- |
| **Ответить** | Customer and staff | A public staff reply starts a 48-hour wait for the customer and queues a notice |
| **🔒 Заметка** | Staff only | Text only, even on a closed ticket. No customer notice, public activity change or new deadline |
| **Закрыть** | Your chat view | Hides the presentation. History and ticket status remain |

Check the ticket number and active prompt **before typing**. For a public reply wait for **Ваш ответ увидит клиент**. For private work require **Только для команды** or the private note prompt. Cancel the previous input before switching. In your own customer ticket a public reply counts as the customer's message.

For example, “Refresh the profile in the app and tell us the time and exact error if it still fails.” A useful private note records that quota and expiry were checked and whether a specialist needs to review a payment. Never request a token, private key, complete subscription, bank card or login code. Keep personal data out of notes and screenshots.

<a id="topic-3"></a>

## Send and verify

- One action accepts one message or one compatible media group. Replies allow text, photo, document, video, audio or voice. An album can contain up to ten compatible items. Captions and formatting are retained. The first accepted part can appear before the others. A later part updates the original record without starting a second conversation or extending the deadline.
- Wait for the controls to appear. A reply received in the same whole second as their acknowledgement can be rejected. Check the current destination and send a fresh message only after confirming the prior attempt was rejected. Avoid quoting another card. The form lasts one hour and can survive a restart.
- Verify the saved entry in the correct history. A saved message and a delivered notification are separate events. If Telegram's result is unknown, check the history and operational records. Do not duplicate the answer to force a notification. An inaccessible attachment can leave its caption visible. Request a sanitized replacement only if needed.

<a id="topic-4"></a>

## Close or escalate

A customer response returns the ticket to **Ждут поддержки** and cancels the 48-hour wait. A public staff answer starts a fresh wait. Eligible conversations close automatically after the deadline when the worker runs. An owner notice and a system record are created. Notes and views leave that clock alone.

Use **Завершить обращение → Подтвердить** after resolution. Read the latest messages if the ticket changed. **Открыть снова** requires a closed ticket and no other active ticket for the owner. Staff are exempt from the customer's hourly reopen cooldown. A new customer ticket has its own one-hour creation limit. Do not close an unrelated active ticket to bypass a restriction.

| Problem | Safe action |
| --- | --- |
| Old button or unavailable form | Open the ticket again and check your current role, status and latest entry |
| Private note controls could not be removed | Stop public replies. Restore the intended ticket and verify the active prompt. Escalate persistent delivery failures |
| Money debited, right missing | Record the order number and time, protect the conversation and route to [payment review](payments.md). Avoid promising an automatic refund |
| Possible credential disclosure | Stop copying the material and notify the responsible administrator through the agreed private process. Hiding a message cannot revoke a credential |

See [customer instructions](customer-support.md), [administrative operations](service-desk.md) and [technical lifecycle](support.md).
