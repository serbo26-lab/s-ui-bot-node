# Running the subscription catalog

[English](offers.md) | [Русский](offers.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Prepare a group](#topic-1)
1. [From draft to sale](#topic-2)
1. [Changing a live offer](#topic-3)
1. [Recognize manually provisioned access](#topic-4)
1. [Purchase and renewal](#topic-5)
1. [Change a tariff](#topic-6)
1. [Trials, conversion and repeat eligibility](#topic-7)
<!-- /contents -->

**Before opening sales on the corrected build**, review existing prices. New or edited paid periods, enablement and publication require at least 1.00 RUB. Legacy 0.01–0.99 RUB entries stay stored and are excluded from new purchases, renewals and change pricing. If the owner has not approved a new price, leave the entry untouched. Saving any period edit, even switching it off, requires a valid price. Check for another valid renewal period before disabling one. Existing orders and grants keep their terms. For [trials](new-trials.md), a cheaper invalid public term pauses inheritance for existing grants while new grants use eligible prices.

A configured administrator opens `/admin` → **Подписки и продажи**. A customer needs an available menu entry and current rights at confirmation. Both examples pictured below use the offline Russian screen catalog with fictitious terms. The pictures illustrate navigation only. See [acceptance](acceptance.md) for what has actually been exercised.

<a id="topic-1"></a>

## Prepare a group

1. Finish [node installation](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/nodes-quickstart.md) in the panel. Assign **whole nodes** to a named group. Check the template, agent and actual connectivity in the panel separately. The bot reads group names, node assignments and the IP policy. It cannot deploy an agent or create a group.
2. Check every assigned member, including disabled ones. The reader needs `assignment_mode=node`, `agent_protocol=2` and a positive `template_target_version`. At least one member must be enabled. A name from a client or a saved rule can appear with zero nodes. You can bind it to a draft but cannot publish it yet.
3. Review the IP module and group override. A group limit of zero explicitly allows unlimited IPs. With enforcement off the effective policy is unlimited. Client overrides may differ. The location count includes disabled members and says nothing about reachability. If either fact is unknown, check [API access](install.md) and refresh before promising capacity.

<a id="topic-2"></a>

## From draft to sale

1. Open **Тарифы и периоды → Новый тариф**. Send a unique, clear public name on one line (up to 256 characters), review it and tap **Создать черновик**. Check **Название** and add a formatted message with **Описание → Сохранить изменения**. Use **Убрать описание** to clear it. A draft stays private.
2. Choose **Группа панели**, select the exact name and review **Подтвердить группу**. Refresh if an administrator changed membership during review. A saved mapping alone leaves all clients untouched.
3. Open **Периоды и цены → Новый период**. For an existing period use **Изменить условия**. Set each field independently. For a finite example choose 30 days, 300 RUB and 100 GB, enable reset and enter 10 days. Ensure the period is on with **Включить период** if needed, then **Сохранить период**. Reopen to check. A second 90-day period can have a different price and unlimited traffic.

| Field | Rule and common error |
| --- | --- |
| Срок | Positive whole days. Changing days leaves the price and quota alone. |
| Цена | At least one RUB before discounts with up to two fractional digits, e.g. `125,50` or `125.50`. Stored as 12550 kopecks. |
| Трафик | Positive decimal, up to nine fractional digits. The GB label uses 2³⁰ bytes, rounded to the nearest byte with halves up. Choose **Безлимит** explicitly instead of typing zero. |
| Включить сброс трафика → Интервал сброса | Positive whole days, finite traffic only. **Выключить сброс трафика** leaves one quota. Unlimited traffic has no reset. |

![Offline example of a tariff card](images/bot-offer.png)

4. Use **Предпросмотр**. Check price, duration, quota, reset, locations and IP limits. Preview creates no order. Choose **Опубликовать → Опубликовать тариф** with a ready group and at least one enabled period. Check that the purchase menu is enabled and inspect `/catalog` without confirming an order. An obsolete confirmation requires a new review.
5. For a suspension choose **Скрыть из продажи → Скрыть тариф**. This works even during a panel outage. Hidden offers disappear from new purchases and change targets. Existing subscribers retain their rights and can renew when eligible. Visibility can return to published, never to draft.

<a id="topic-3"></a>

## Changing a live offer

- Move a tariff or period one place using the arrows. Editing a title or order leaves the keys unchanged. A change to a price or quota affects subsequent reviews. An existing order keeps its saved commercial terms, including reset and duration. No recalculation of paid rights follows a price edit. See [payment states](payments.md) before answering an invoice dispute.
- Disable an unused sales option if it must remain in history. Keep one enabled period on every hidden or published offer. Removal requires confirmation and can be blocked by trial or order history, aliases or panel access, even if expired. If an old client's period is uncertain, preserve the period. Do not edit SQLite to force removal.
- For an existing hidden or published tariff use **Перенести в другую группу → Подтвердить перенос** after checking the new membership. This changes assignments for recognized subscriptions of that offer, including expired and disabled ones. Clients of other offers in the original group stay put. Compare identity, links, expiry, enablement, quota, usage and reset after transfer. Older paid orders use the current mapping.
- Track each client's result. A partial move is possible. If interrupted, follow [transfer recovery](catalog-group-binding.md#recover-an-interrupted-tariff-move). Avoid manual edits during this operation. With ordinary writes two zero traffic counters may prevent safe preservation. Check the matching conditional API, current identity and readback before resolving a blocked item.

<a id="topic-4"></a>

## Recognize manually provisioned access

Use the numeric Telegram ID verified in the [user directory](service-desk.md). Retrieve the actual commercial keys from an authorized read-only copy of the **bot** database. This query uses the [example installation](install.md).

```sh
sqlite3 -readonly /var/lib/sui-bot/state.sqlite \
  'SELECT o.key, o.title, p.key, p.days, o.state FROM catalog_offers o JOIN catalog_periods p ON p.offer_key=o.key ORDER BY o.key, p.key;'
```

In the panel, check the intended owner, name, actual group, credentials, expiry and technical limits. Enter space-separated markers in `desc`. Replace all example values with verified data.

```text
TGID=123456789 PLAN=sample PERIOD=monthly PERIOD_DAYS=30 MANUAL=1
```

- Use one positive numeric `TGID` and one exact recognized `PLAN` key or [mapped alias](commercial-marker-import.md). Never infer a key from a public title, username, group or a split at an underscore. `PERIOD` and `PERIOD_DAYS` are optional. Keep the actual period key and nonnegative whole day count when known. `MANUAL=1` confers no rights by itself.
- Reopen **Мои подписки** as the owner. A recognized card should appear even without a bot order. Duplicate, malformed or empty markers, unknown plans and a separate `TEST` marker can prevent paid recognition. Investigate with [native reads](native-panel-reads.md) before changing any owner. A valid marker can expose links to its owner. Treat reassignment as sensitive.
- The card establishes technical access only. It creates no paid invoice, financial history or referral credit.

<a id="topic-5"></a>

## Purchase and renewal

In **Подписки и продажи → Когда разрешить продление** enter the window in days and choose **Сохранить срок**. Zero allows renewal at or after expiry. With seven days, a customer having eight days left must wait another day. A positive fixed expiry is required. Resolve a delayed start in the panel before reviewing a change.

```mermaid
flowchart TD
    A["New purchase in /catalog"] --> C["Select enabled period"]
    B["Owned card in renewal window"] --> C
    C --> D["Review current group, terms, discount and target"]
    D --> E{"Still eligible and no open order?"}
    E -->|No| F["Refresh or resume /payment"]
    E -->|Yes| G["Reserve order and request invoice once"]
    G --> H["Verify payment with provider"]
    H --> I["Apply saved terms and read back"]
    I --> J["Check subscription card and delivery"]
```

Use `/catalog` to buy or **Мои подписки → Продлить** for the selected paid access. Confirm the [review](customer.md) only after checking the exact target. One open order can block other purchases, renewals and changes for the same account. If the panel changes or a payment is uncertain, use [payment recovery](payments.md) before trying again.

Renewal adds whole days of 86,400 seconds from the later of current time and expiry. Compare both time and traffic after application.

| Old and new policy | Result on renewal |
| --- | --- |
| Both finite without reset | Add the purchased quota to the original limit and retain usage. 100 GB with 40 used plus 50 yields 150 with 110 available. |
| Both unlimited | Keep usage and no limit. |
| Both cyclic | Replace the allocation. Preserve a future reset and current usage. If due, reset and schedule from now using the new interval. |
| Policy type changed | Apply the new quota and reset usage. Start a new interval for a cyclic target. |

<a id="topic-6"></a>

## Change a tariff

Open **Мои подписки → Сменить тариф**, choose another published offer and check the remaining time. For an unexpired fixed term, each offer independently selects its nearest enabled duration. Ties prefer longer durations, then the stable key. The charge before personal discounts equals the difference between exact daily rates multiplied by the exact remaining time. Round a positive result to whole RUB, halves up, minimum 1 RUB.

```mermaid
flowchart TD
    A{"Active fixed term?"} -->|No| B["Review full new period from now with reset"]
    A -->|Yes| C{"Compare daily rates"}
    C -->|Lower| D["Change blocked"]
    C -->|Equal| E["Confirm free change"]
    C -->|Higher| F["Review supplement and discount"]
    B --> G["Verify full payment"]
    F --> H["Verify supplement"]
    E --> I["Keep expiry and usage, replace quota"]
    H --> I
    G --> J["Read back new terms"]
    I --> J
```

Example with ten days left and only 30-day periods priced at 300 and 450 RUB. The difference is 5 RUB per day, so the base supplement is 50 RUB. Equal rates require explicit confirmation without a charge or referral credit. A lower rate is blocked during that term. With the corrections, a paid offer that retains usage must leave traffic available. If usage catches up after payment, reconcile the outstanding service obligation before retrying. With expired or perpetual access the customer selects and pays for a full new term starting now. See [pricing](change-pricing.md) and [technical application](existing-access.md).

<a id="topic-7"></a>

## Trials, conversion and repeat eligibility

```mermaid
flowchart TD
  A[Customer requests trial] --> B{Eligible and no client with TGID}
  B -->|No or unknown| C[Stop and review]
  B -->|Yes| D[Reserve and request creation]
  D --> E{Original identity confirmed}
  E -->|No| F[Read-only panel recovery]
  E -->|Yes| G[Trial card]
  G --> H{Purchase reserved before retention boundary}
  H -->|Yes| I[Pin conversion of this record]
  H -->|No| J[Separate purchase]
  I --> K[Verify target and execution after settlement]
  J --> K
```

Under **Подписки и продажи → Тестовый доступ**, review one setting at a time and choose **Сохранить**. Reopen after a conflict. Use **Описание теста** for the public formatted text without variables. Use **Условия и предпросмотр** before lowering retention. Check the basis, number of expired records, protected or pending grants and whether cleanup is automatic.

![Offline example of trial settings](images/bot-trial.png)

| Control | Effect |
| --- | --- |
| Выдача новых тестов | Same switch as the menu policy. Switching off preserves existing tests. |
| Срок нового теста | Positive whole days, initially ten. Does not extend an existing grant. |
| Хранение после окончания | Whole days from zero. Keeps the option to convert the same card after expiry without extending access. |
| Повторный тест, Ожидание до повтора | Require permission, elapsed whole days from recorded completion (zero allowed) and no current client with the TGID. |

1. Find the lowest **total** price of at least one ruble of an enabled public period before discounts. Offer order and key, then period order and key settle ties. That period supplies quota, reset and group. Repair a broken cheapest option first. The bot cannot silently fall back to a more expensive one. A worker can propagate changed technical terms to unconverted trials asynchronously.
2. The customer opens **Тестовый доступ → Получить тест**. Any panel client with the same numeric TGID blocks issuance, including disabled, expired, old TEST or unrecognized access. Missing observations also block it. After success check the trial card. After an uncertain response use recovery to read the original result. Repeated taps do not authorize a second creation.
3. Suppose expiry is 12:00 UTC on 1 June and retention is two days. Until 12:00 UTC on 3 June a reviewed and reserved purchase converts the exact grant, even if payment arrives later. At 12:00 on 3 June or later a new review selects a separate purchase. The old trial remains untouched by that purchase even when still present. Zero retention places the boundary at expiry. A changed card or boundary crossed before reservation requires a new review.
4. For cleanup, ordinary APIV2 permits assessment only. With conditional writes, deletion also requires the latest matching grant, original creation timestamp, matching expiry, elapsed current retention and no conflicting work or payment. Do not copy identity from a replacement card. Check protected cases manually. Deletion leaves history intact. Disabling early alone does not establish completion. If deletion was first seen after the fact, the observation time can start the repeat wait. Old trials are outside this history.

For a disputed result compare [trial records](new-trials.md), [purchase targeting](purchase-checkout.md#which-card-is-purchased) and the [payment record](payments.md) before intervening.
