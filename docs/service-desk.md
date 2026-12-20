# Running the service in Telegram

[English](service-desk.md) | [Русский](service-desk.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Find a customer and handle a request](#topic-1)
1. [Restrict bot access](#topic-2)
1. [One recipient or a broadcast](#topic-3)
1. [Referrals and discounts](#topic-4)
1. [Schedule expiry reminders](#topic-5)
1. [Manage Telegram proxy links](#topic-6)
1. [Add external subscription sources](#topic-7)
1. [Read the business report](#topic-8)
<!-- /contents -->

Use the private chat of a configured administrator. Open `/admin`. The role comes from `telegram.administrators` in the [protected configuration](install.md). There is no separate limited support login. A test participant is not an administrator. Review access before giving a colleague permission. The offline example shows stock Russian labels.

![Administrator home, synthetic screen catalog](images/bot-admin.png)

<a id="topic-1"></a>

## Find a customer and handle a request

1. Open **Пользователи**. **Активные** starts with known accounts with enabled, current recognized paid access or a genuine new trial. A paid card can be unlimited or use delayed start. Depleted volume alone does not remove someone from this list. If the panel cannot answer, use **Все пользователи** or **Найти пользователя**. An unavailable source is different from an empty list.
2. Browse ten entries per page, most recent bot contact first, or enter a positive Telegram ID or an exact username with or without `@`. Name matching ignores case and searches all known customers. Check the ID of every match if names collide. A panel-only owner may have no bot profile. Opening a search cannot register one.
3. Open the profile and verify ID, latest activity, reachability, restrictions, subscriptions, orders, money and referrals. Page through subscriptions and compare panel facts. **Обновить** rereads the data. Use **Все обращения** for context and **Платежи** for the [event trail](payments.md). Back should return to the same profile or source list and filter. When a button is stale, reopen the current source.
4. For a service incident, review the [operator guide](operator.md). Separate an internal note from a customer reply. Before closing, check the last incoming message, attachments and response delivery. Verify notification and reopening on the [customer side](customer-support.md). Never paste access URLs into staff notes.

<a id="topic-2"></a>

## Restrict bot access

In a known customer's profile use **Заблокировать в боте**. Enter a factual private reason of 1–2,048 UTF-16 units, check the numeric recipient and choose **Подтвердить изменение**. **Изменить причину** revises the draft. Return without confirmation to cancel. Verify the event, actor and date on the profile. For reversal use **Разблокировать в боте** and confirm. Administrators are protected. A concurrent change requires a fresh review.

The restriction blocks ordinary incoming actions. It leaves panel access, subscription time and payment processing intact. Broadcast and reminder delivery also check recipient restrictions. Do not rely on a restriction to stop all outbound work, especially direct messages. History survives unblocking. Review [the exact boundaries](customer-restrictions.md) before choosing an action.

<a id="topic-3"></a>

## One recipient or a broadcast

**Confirmation can send real messages.** Use authorized accounts and review content separately from the control card. Closing a confirmed form does not recall a message.

- Open **Написать пользователю** from home or the profile. Search by an exact name or specify the numeric ID. In service mode an ID outside the registry may be attempted. The prototype limits recipients to its allowlist. Check the selected ID before entering text and before **Отправить**. One formatted text of up to 4,096 UTF-16 units is supported, without media or URL buttons. To correct it, edit and review again. A refusal is terminal. Telegram may deny a chat even for a valid ID. See [direct messages](direct-messages.md).
- Choose **Рассылка**. Supply text or one ordinary photo with an optional caption. Albums and other media are unsupported. Use **Настроить кнопки** for up to eight labelled addresses, one per line, for example `Guide | https://example.test/guide`. Check each address separately. Use **Убрать кнопки** to clear them. Review all parts of the separate preview. Changing content requires a new preview. An uncertain preview cannot be safely resent. **Отменить черновик** cancels before confirmation.
- Choose **Активные платные** (default), **Активные тестовые**, **Платные и тестовые** (distinct union) or **Все пользователи бота**. Administrators are excluded. The all-known audience omits known unreachable accounts. Access audiences can include panel-only owners and retain unreachable accounts with a warning. A missing panel read cannot establish zero recipients.
- Compare recipient count, exclusions and warnings again. Only **Подтвердить рассылку** commits delivery. If membership changed, review again. The worker does not add new recipients later. **Обновить** checks pending, fully sent, refused, skipped and uncertain counts. Telegram acceptance cannot prove reading. Do not recreate an uncertain send or expect scheduling or a campaign history screen. See [broadcasts](broadcasts.md).

<a id="topic-4"></a>

## Referrals and discounts

Customers use **Мой профиль → Приглашения и скидка → Скопировать приглашение**. The first accepted link binds two known identities while the program is active. Self-invitations and replacing an existing inviter are refused. A visit alone adds no discount. With schema 69, credit requires both a verified payment and successful fulfillment of the same positive order while awards are enabled. Either fact can arrive first. A trial, free change, panel marker or manual grant alone earns nothing. A later receipt for a manually fulfilled order can qualify once without another grant. Repeated purchases by one friend count once. Partial refunds retain credit.

Check older awards separately. Schema 68 could credit a manual grant without a receipt. The upgrade retains those records and frozen discounts. Escalate discrepancies to the owner before changing any historical benefits.

- In **Подписки и продажи → Приглашения и скидка** inspect the actual policy. The initial values are 5% for the first qualifying friend, 2.5 additional percentage points for each subsequent distinct friend and a 50% cap. Two qualified friends yield 7.5%. On 101 RUB the discount rounds **up** to 8 RUB, leaving 93 RUB. At least one ruble remains due. A positive charge below one ruble is not eligible for this checkout.
- Choose **Работает**, **Пауза · скидки действуют** or **Пауза · скидки не действуют**, then **Подтвердить изменение**. Both pauses stop new bindings and awards and retain history. Only the latter suppresses earned discounts. This screen switches modes. The displayed percentages are not editable here. Saved orders retain prices.
- Compare invited and qualified counts with the profile. A verified full reversal removes that contribution. Another eligible order by the same friend can preserve the count. Check [financial events](payments.md) and [legacy import](migration.md) before attributing discrepancies to a current purchase.

<a id="topic-5"></a>

## Schedule expiry reminders

1. Open **Интерфейс и тексты → Напоминания → Расписание**. Set **Платные подписки** and **Тестовый доступ** independently. Choose any of the four advance stages, **Включить / выключить**, **Задать в днях** or **Задать в часах**, then **Сохранить изменение**. Intervals are positive integers and must strictly decrease even for disabled stages. Defaults are 3 days, 2 days, 1 day and 12 hours. Expiry itself is a fixed fifth event. See **Тексты уведомлений** for the [eleven variants](texts.md).
2. Open the appropriate queue and use **Обновить без отправки**. It shows what is due now. With ten hours left and default stages the nearest applicable warning is the twelve-hour stage. Missed stages are not reconstructed. Perpetual access has no expiry event. A finite paid card can qualify even if disabled or depleted. An unexpired or perpetual paid right suppresses advance trial warnings and makes trial expiry informational.
3. Scheduled checks use five-minute slots, up to 32 admissions per pass. **Проверить и отправить… → Проверить и отправить** requests a real delivery run. Check the recipient, current expiry, known private contact, restriction, enabled type, template and delivery history first. A repeated confirmation keeps the same run. A changed expiry can begin another cycle.
4. Check **Отправленные**, **Ошибки**, **Проверки и запуски**, **Статистика** and **Архив**. A completed check does not guarantee delivery. Unknown or partially sent work is withheld from fresh sends. If a recipient is missing, verify reachability, matching TGID and recorded receipts. An unavailable panel is an observation failure. Inspect [reminder recovery](expiry-reminders.md) before intervening.

<a id="topic-6"></a>

## Manage Telegram proxy links

Open **Telegram-прокси → Добавить ссылку**. Enter a one-line label up to 64 UTF-16 units and the complete existing `tg://`, `https://` or `http://` URL without spaces. Review it privately and **Сохранить**. Set the shared default to paid or paid plus trial. On each card select **По общей настройке**, **Всем**, **С платной подпиской** or **С подпиской или тестом**. Confirm changes and check order with **Выше** and **Ниже**. Review the entry switch and shared menu switch before investigating an absent link.

Private entries require a recognized unexpired or perpetual term or, where allowed, a genuine current trial. This check uses term rights independently of the enable flag and traffic. With unreliable rights only public entries remain available in an enabled section. Hiding or removing an entry cannot invalidate a copied URL. The bot stores links and does no proxy installation or connection check. See [eligibility and limits](telegram-proxies.md).

<a id="topic-7"></a>

## Add external subscription sources

1. Under **Подписки и продажи → Внешние источники → Добавить источник** choose who reads the input. **Отдельные ключи** accepts individual links or a file URL expanded by the bot. **Внешняя подписка** keeps one URL that the panel reads. A connection check is outside both operations. Do not send live keys through a public chat.
2. In [configuration](install.md) approve only exact trusted destinations. Public HTTPS downloads use the bot's bounded downloader. A numeric loopback HTTP file requires a port, path and exact `source_trust.local_downloads` entry. Native feeds require `source_trust.native_feeds` including any query. Loopback refers to the reader's host. Validate the panel host's DNS and redirect policy separately. Approval for one reader grants nothing to the other.
3. Enter a private name up to 60 characters and submit text or TXT. Expanded sources accept up to 1,000 key lines before deduplication and 256 KiB. A malformed entry can reject the entire input. Use a URL with a file path for downloads. A pathless HTTP(S) URL with an explicit port denotes a proxy in individual-key mode. See [formats and limits](external-sources.md).
4. Review the checked input and **Подтвердить изменения**. A new enabled source has no audience. Open **Где доступен**, select tariffs (hidden ones are possible) or **Тестовый доступ**, review the subscription count and confirm. No selections means no delivery. The estimate counts eligible subscriptions, not unique customers or successful writes. Cancel when unavailable.
5. **Проверить источник** refreshes the check. A failure retains the previous usable entries. Scheduled refresh handles up to four enabled expanded URL sources oldest first with a persistent 15-minute interval. Literal keys and panel feeds are excluded. There are up to 64 sources and at most 2,000 deduplicated contributions per audience, also subject to a size limit.
6. In ordinary mode check and compare only. For actual updates verify the [conditional panel API](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/conditional-client-api.md) before enabling `panel.conditional_client_writes`. Compare the correct client's links after reconciliation. Up to eight managed clients are considered per pass. With a stale revision the worker reads again. Keep unrelated and manual rows intact, including identical manual URLs. Never mark manual links with `bot_external_source:<id>`. To withdraw, remove the assignment or disable the source and verify the resulting owned rows. Copied credentials remain usable until revoked at origin.

<a id="topic-8"></a>

## Read the business report

Open **Мониторинг**, choose **Сегодня**, **7 дней**, **30 дней** or **Всего**, then **Действия и продажи** and **Обновить**. Check the configured time zone. Today starts at local midnight. Seven and thirty days include today. The upper bound is the observation time. The totals for known and unreachable accounts describe the current registry. Active here means bot interaction. One person can produce many events. Administrators are excluded. Gaps and tracking start dates matter.

Compare executed orders with application times and receipts with verification times. Separate order principal, gross receipts, refunds, free changes and manual service. These figures cannot establish a merchant payout. Imported history contributes known facts only. If figures disagree, check [monitoring](monitoring.md), the [payment register](payments.md) and [migration evidence](migration.md) before editing settings. Use [operations](operations.md) for a service interruption.
