# Telegram interface copy and review

[English](interface-copy.md) | [Русский](interface-copy.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Writing a screen](#topic-1)
1. [Facts that must survive editing](#topic-2)
1. [Reviewing a change](#topic-3)
<!-- /contents -->

The Russian interface uses editable SQL content. The resource file in
`resources/prototype.ru.json` supplies stock values. The code chooses the
available actions, enforces permissions and supplies current facts to the
renderer. A label change must keep the original action and authorization
checks. For storage and editing, see [SQL text editing](sql-text-editing.md).
For transport limits, see [content delivery](content-delivery.md).

<a id="topic-1"></a>

## Writing a screen

1. Give the card a short title. Open with the result, the current status
   or the decision the reader needs to make. Keep one subject per block.
   Use native bold for short headings and the main amount.
2. Address the customer respectfully in Russian. Describe what changed and
   what the person can do now. After an uncertain payment or message delivery,
   describe what is known. Offer refresh or the applicable recovery action.
3. Put the distinguishing detail early in a button. If a group has a long
   name, the picker can show its row number and both ends of the name.
   The review and the stored action must use the exact original spelling.
4. Keep cancellation, closing the current card and irreversible changes
   distinct. Return to the same parent and selection when possible.
   When the last page disappears, show the nearest remaining page.
5. Keep configuration, payment evidence and operational details in
   administrator views. A customer needs their own order or ticket number.
   A referral without a public username can be shown by its position in
   the current list. See [support presentation](support-presentation.md)
   for author privacy and private notes.

Customer screens use a bold paragraph for a stock title. Keep a custom
title's own entities. Use a single primary action for the next step. Payment
links use the success style and both connection formats have their own copy
button when Telegram accepts the full address.

Opening subscriptions displays one card. With several subscriptions the
heading reports the current position. The navigation buttons target exact
native client IDs. The controller checks ownership and reloads the selected
client before every switch. It never uses an index as proof of ownership.
The subscription card places complete inline code spans inside a collapsed
details block with automatic entity detection disabled. The invitation screen
uses a regular code entity for the referral address. Ordinary VPN messages
retain spoilers and disable previews. An address that exceeds the 3,000-unit
page budget is replaced by a support instruction instead of a partial URL.

The customer profile and the staff profile share the order projection. The
customer summary contains up to three managed subscriptions per page (active totals are kept separately) and the remaining
count. Order, support and referral totals use a details block with complete
ordinary text fallback. The profile opens subscriptions in a separate
owner-bound view. Only operators can open a customer profile from a ticket.
Customer messages never include staff identities or internal notes.

The SQL defaults synchronizer preserves edited text. Check the new stock
keys starting with `ux.` and review existing custom templates before deploying.
A custom template may omit timestamps or keep the previous layout. Test
narrow screens, copy buttons and the ordinary fallback on actual Telegram
clients before marking the new layout verified.

<a id="topic-2"></a>

## Facts that must survive editing

| Area | Required distinction |
| --- | --- |
| Access | A known zero, unlimited access, a disabled limit and an unavailable observation have different meanings. IP limits refer to simultaneous IP addresses. |
| Time | Show dates in the configured time zone. Share the remaining-time renderer with reminders. Preserve seconds near expiry, delayed activation and unlimited duration. |
| Traffic | Use the native quota, current usage, lifetime usage and reset policy. Omit a reset unit when its interval is unknown. |
| Purchase | Show the selected tariff, duration, quota, reset, locations and IP limit. Identify the trial that will keep its link. State which allowances start over. |
| Renewal | Name the current tariff once. Show how purchased days affect active and expired access and what happens to usage. |
| Change | A prorated change ends at the original expiry. Label that option accordingly. The rate period in the calculation does not extend the subscription. |
| Money | Preserve price, discount, amount due, potential provider commission and order number. Use integer amounts and display rubles with a decimal comma. Free changes have no commission prompt. |
| Settlement | An order can already be fulfilled when payment is disputed. Show both facts, suppress another payment request and keep the case visible in the staff registry. |
| Monitoring | Keep customers and settled amounts in the overview. Open actions and sales for the selected period. Keep incomplete coverage and missing data visible. |

<a id="topic-3"></a>

## Reviewing a change

Edit text and its entities as a unit. Telegram offsets count UTF-16 code
units. A formatting boundary may enclose a variable but must never split it.
Keep names, punctuation, emoji and links as literal data. Preserve optional
empty values and intentional deletions. Namespaces isolate editor help,
preview and save actions for each kind of content, including Telegram proxy
descriptions and the welcome message.

Check the complete card and keyboard through the composed dispatcher. Cover
an empty list, a long description, a changed source, cancellation, a replayed
callback and a restart. Confirm the same customer and staff permissions on
refresh. Inspect background notices separately from list and detail cards.

An archived amount keeps its original currency. A missing refund has no
currency. Payment history uses the latest verification time across automatic
checks and operator recovery. A dispute after service remains visible under
both fulfilled orders and cases requiring investigation.

Focused regression coverage includes `tests/test_interface_copy.py`,
`tests/test_payment_navigation.py`,
`tests/test_catalog_preview.py`, `tests/test_subscription_values.py`,
`tests/test_proxy_ui.py`, `tests/test_monitoring_ui.py` and
`tests/test_reminder_delivery_ui.py`. Local transports validate native
entities, rendered text, button targets and navigation. Actual Telegram
clients are still needed to inspect line wrapping, accessibility and
keyboard presentation on different screen sizes.

The reply keyboard allows manual collapse and stays available after use.
Its input hint is stored under `menu.placeholder`. Telegram clients choose
the appearance and position of the keyboard toggle.

Private reply keyboard selections are ordinary messages. After the handler
returns, the bot tries to delete the incoming message matching a current
SQL menu caption. Manual entry of exactly the same text is indistinguishable.
A deletion error does not retry the action or invalidate the new card.

Migration 70 stores private notes only in the bot database by panel key, owner and client ID. The editor rechecks ownership before writing. Card links and native copy buttons share the same fresh client snapshot. Old connection callbacks reopen the card. Opening the details block and copying are local Telegram actions without bot callbacks.
