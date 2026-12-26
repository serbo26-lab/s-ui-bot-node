# Using your subscription in Telegram

[English](customer.md) | [Русский](customer.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Open the menu](#topic-1)
1. [Try the service](#topic-2)
1. [Choose a plan and pay once](#topic-3)
1. [Connect a device](#topic-4)
1. [Read limits and use several devices](#topic-5)
1. [Renew or change a plan](#topic-6)
1. [Profile, referrals and notices](#topic-7)
1. [Get help](#topic-8)
<!-- /contents -->

Use the private chat with the bot identified by your service. Check the username before opening a link or paying. This guide keeps the Russian button labels you see in Telegram and explains what they do. Services can customize the wording and hide sections. The images are examples from the offline screen catalog with fictional data. They do not show live accounts or a particular Telegram app.

<a id="topic-1"></a>

## Open the menu

Send `/start`. If the keyboard is missing or outdated, finish or cancel any open form, then send `/menu`. A menu change may arrive with a short message. Tap **FAQ** for instructions, follow the topics and return with **← Назад** or **К началу FAQ**. If available, **Информация** contains the service's information, contact links and **Обратная связь**. For a tracked request use **Поддержка**.

![Example customer keyboard with purchase, subscriptions, profile and support](images/bot-menu.png)

<a id="topic-2"></a>

## Try the service

If **Тестовый доступ** is available, open it and check the duration, data allowance and renewal conditions. Opening the screen will not start the trial. Choose **Получить тест** once when ready. Open **Мои подписки** and check the trial card. If the result is pending, wait and select **Проверить результат**. A missing button can mean trials are disabled, the check could not finish, you already have a record (even expired) or a repeat is unavailable.

Test time and traffic do not carry over as a bonus. A purchase can convert your existing trial while it is retained, including after its access has ended. After that window it can create a separate subscription. Read which one is named on the review screen. Keeping the trial card does not extend its working life. After payment, refresh the subscription shown in the order and compare links before removing a saved profile.

<a id="topic-3"></a>

## Choose a plan and pay once

1. Open **Купить подписку**, select an offer and compare its locations, IP limit, duration, traffic and reset interval. Choose a period. If a proposed period disappears, reopen the offer.
2. On the review screen check the plan, customer discount, amount due and whether you will receive a separate subscription. Use **← Назад** to change the selection. **Подтвердить заказ** confirms the order.
3. Choose **Оплатить** on that order. Check the final amount and any fee on the payment page. Never send a card number, password, one-time code or bank screenshot containing personal details to the bot.
4. Return to the same order and choose **Обновить**. If necessary use `/payment` for the open order or **Мой профиль → Мои платежи** for history. Open the order and choose **Проверить оплату** when offered. Payment can be verified before access is ready. Wait for the service result and check **Мои подписки**.

| Choosing a period | Reviewing the price and discount |
| --- | --- |
| ![Example period choice with location and IP terms](images/bot-select.png) | ![Example checkout review before confirmation](images/bot-buy.png) |

**If money was debited, do not pay again.** Keep the order number, amount and time. A closed message does not cancel payment. Use **Закрыть счёт** only when offered and you know that you have not paid. Read the confirmation. Closing locally cannot guarantee cancellation at the bank or reverse a debit. For a late payment, dispute, refund or unclear status, contact support with the order number.

<a id="topic-4"></a>

## Connect a device

1. Open **Мои подписки** to view the first subscription. The heading shows your position when you have more than one subscription. Use **Следующая** and **Предыдущая** to switch in the same message. Check the name, plan, status and expiry before proceeding.
2. Select the subscription with the arrows. Tap the **Добавить** button for your app and confirm the import. If the button is missing or the app fails to launch, expand **Ссылки для подключения** and copy the entire address. Short addresses also have a copy button. Choose **Заметка** to add a private label, replace it by sending a new line or delete it. Enter up to 100 characters within ten minutes.
3. Obtain the recommended client from a source you trust. Use its subscription import by URL. Import privately, update the profile, select an available connection and allow the operating system's VPN permission only for that trusted app. Check a permitted website. Names and availability of controls depend on the app and version. Consult the service's FAQ for tested combinations.
4. Refresh the saved subscription **inside the client app** after a change. **Обновить** on the bot card refreshes the information shown there. Reimport a changed link if necessary. Check the selected profile before deleting any old one.
Happ and Clash Mi are enabled by default. The administrator can also offer Shadowrocket, Sing-box / JSON and a plain URL. Shadowrocket server and rule links have separate copy controls. Switching cards changes all addresses and buttons.

If **Ссылки подключения пока недоступны** appears, tap **Обновить**. Contact support if the warning persists. If the administrator hides all formats, the links section is omitted.

![Example subscription card with hidden links, traffic and renewal actions](images/bot-card.png)

> **Keep the URL private.** Anyone with it may obtain your connection details. Hiding it in chat cannot revoke copies. Avoid public QR tools, shared clipboard history and online converters. If exposed, contact support immediately to replace access.

<a id="topic-5"></a>

## Read limits and use several devices

Check current usage against the allowance. For example, 3 GiB used out of 10 GiB leaves 7 GiB for this cycle. The lifetime total can be larger. A scheduled reset concerns the current allowance. It does not extend the end date. Unlimited traffic still has any applicable time and IP limits.

When the card shows **Трафик исчерпан**, the import buttons disappear. Copying an address does not restore access. After a traffic reset or quota increase, tap **Обновить**. Import buttons return when the subscription is usable again and the panel offers the selected app.

Use only your own authorized devices. The IP limit concerns active source addresses. Several devices on one network may share an address, while a switch between Wi-Fi and mobile data can temporarily show two. Stop traffic on the old connection, wait for the service's activity window and try again. Unknown means the count could not be established. The last confirmed IP-limit excess is shown in the subscription card; a dash means no recorded confirmed episode and unknown means the panel does not provide the fact. No automatic excess message is sent. If the service provides numbered WARP tunnels, use a different number on each device. **Telegram-прокси** entries, when available, apply to Telegram only.

<a id="topic-6"></a>

## Renew or change a plan

Choose the right card. **Продлить** offers periods when the renewal window permits. Read the new end date and quota conditions before confirming. An unavailable button may mean it is too early, the plan has no suitable period or another order is still open.

With the corrected service, successful fulfillment of a paid renewal or paid change can reopen that subscription even if an administrator had turned it off. A separate purchase leaves other subscriptions alone. A free change, a traffic reset and refreshing the app cannot lift a manual suspension. Restrictions in the bot remain separate. If the panel changes while payment is pending, keep the order number and contact support.

![Example renewal options with prices before discount](images/bot-renew.png)

**Сменить тариф** lets you review eligible plans. While a finite term is active, a more expensive daily rate can require a supplement for the time left. An equivalent rate can require confirmation without payment. A cheaper active-term change is unavailable. An expired or perpetual plan can require the full period price. Compare the expiry, traffic retained or reset, and amount in the review. A paid option is unavailable if the retained usage already reaches its limit. Check remaining traffic even on a free change. After confirmation check the original order, then refresh both the card and your app.

<a id="topic-7"></a>

## Profile, referrals and notices

Open **Мой профиль** to see active plan names and expiry dates. Expand **Платежи, обращения и приглашения** for order, ticket and referral totals. An unavailable panel is reported separately from an empty account. Open the profile from the main menu.

In **Мой профиль** check your Telegram ID, service date and discount. Open **Приглашения** for the personal invitation and conditions. Share the invitation, never your subscription. A friend joining and a purchase qualifying for a discount are separate events. Look at the credited count, maximum and current program status. During a pause earlier discounts may or may not apply. Check the price before confirming.

Under the revised rules a friend counts once after both payment and successful delivery. A trial, free change or manual grant alone does not count. A partial refund leaves credit in place. A full refund removes that purchase from the calculation. Another qualifying purchase can keep the friend credited.

An expiry reminder may open **Моя подписка**. Check the current date on the card even if the notification arrived late. Reminders depend on the service and Telegram delivery. Set your own calendar reminder for an important expiry.

<a id="topic-8"></a>

## Get help

Open **Поддержка → Написать в поддержку**. If you have an active ticket, choose **Открыть переписку → Ответить**. See [messages, attachments and reopening](customer-support.md).

| Symptom | Check before contacting support |
| --- | --- |
| Missing card or link | Use the original private account, refresh the exact card and check service notices. Never try another person's link |
| Import fails or no routes | Match the format, recopy the whole link, check expiry and refresh the app. Report the client version and a sanitized error |
| Connected but no traffic | Check the selected profile, remaining allowance and active IPs. Try one other included connection |
| Charged but no access or unchanged expiry | Check the original order, payment state and correct card. Report the order number and time. Stop before any second payment |
| Old button no longer works | Reopen the section from `/menu`. If an action may already have succeeded, check its history first |
