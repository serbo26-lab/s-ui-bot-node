# Operating Platega payments

[English](payments.md) | [Русский](payments.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Configure one merchant](#topic-1)
1. [Invoice and evidence](#topic-2)
1. [Investigate a payment](#topic-3)
1. [Cancellation, expiry and late confirmation](#topic-4)
1. [Refunds and disputes](#topic-5)
1. [After restart](#topic-6)
<!-- /contents -->

Use the administrator account configured for [sales](offers.md) to review payments. Customers should use the [order guide](customer.md). Never ask for a card number, bank code, merchant secret, checkout URL or subscription link in a ticket. Keep the order number, amount, time and private merchant evidence separate from public logs.

<a id="topic-1"></a>

## Configure one merchant

1. Obtain the Platega merchant UUID and secret through an authorized merchant account. Check the merchant's currency, fee and cumulative refund reporting with the provider before enabling sales. Use dedicated test identities and a controlled provider substitute for offline work. The default HTTPS root is a real service.
2. Follow [installation](install.md) for private files, panel, Telegram, migration and unit. Add the following sections once. The service requires the provider and panel. The prototype can omit the entire payments configuration. Supplying it can create real invoices. Removing it does not cancel paid work already saved. Stop and isolate integrations before a rehearsal.

```toml
[payments.provider]
api_url = "https://api.platega.io/"
merchant_id_file = "/etc/s-ui-node-bot/merchant"
secret_file = "/etc/s-ui-node-bot/provider"
timeout_seconds = 15

[payments.worker]
interval_seconds = 5
batch_size = 8
wake_limit = 256
```

3. For polling alone stop here. Optionally add this listener for faster notification. Polling continues in both cases. This endpoint receives **Platega** events. Keep the Telegram webhook unset.

```toml
[payments.http]
bind_host = "127.0.0.1"
port = 18766
path = "/payments/platega"
request_timeout_seconds = 20
max_inflight = 16
busy_timeout_ms = 3000
```

4. For callbacks terminate TLS on a separately managed HTTPS proxy. Register that public path with the same merchant. Forward only POST to the exact loopback path. Keep exactly one `X-MerchantId` and one `X-Secret`, the uncompressed JSON body and content type. Limit connections, headers, request size (64 KiB body maximum) and read time upstream. Disable body, query and credential logging. Do not publish the plaintext listener. The bot does not configure the proxy or register the URL.
5. Check [startup and recovery](operations.md). After a controlled secret rotation restart the single instance. It reads a credential snapshot once. Check service status, work queue and the callback response in authorized diagnostics. With no merchant test available record the integration as unverified. A running process and a successful callback cannot prove settlement.

<a id="topic-2"></a>

## Invoice and evidence

```mermaid
sequenceDiagram
    participant U as Customer
    participant B as Bot and SQLite
    participant P as Platega
    participant S as Panel
    U->>B: Confirm reviewed order
    B->>B: Freeze terms and claim creation
    B->>P: POST v2/transaction/process once
    P-->>B: UUID and protected checkout link
    B-->>U: Order card
    opt Callback
        P->>B: Authenticated signal
        B-->>P: 200 after recording
    end
    B->>P: Independent GET transaction by UUID
    alt Verified payment
        B->>B: Record receipt and obligation
        B->>S: Claim and send one change
        B->>S: Read back exact target
        B-->>U: Separate delivery after proof
    else Ambiguous result
        B->>B: Keep hold and review
    end
```

- A reviewed order freezes price, discount, term and target. Platega chooses the payment method with the payer. The original request identifies the buyer by numeric Telegram identity. Inform customers of that transfer. The issuer sends once. A missing response leaves an uncertain attempt. Do not request a substitute invoice. The customer can reopen `/payment`.
- Only a separate authenticated `GET /transaction/{id}` can prove `CONFIRMED` for the expected merchant, transaction, payload, RUB and exact charge. The order principal excludes buyer commission. See the [limited commission cases](platega-verification.md) and [totals](settlement-and-renewal.md). Neither a successful redirect, a screenshot, an invoice creation response nor a callback grants access.
- A callback with HTTP 200 has durably queued a signal. Repeated signals are safe. Check path and method for 404/405, headers and merchant for 401, JSON for 400, size for 413, type or compression for 415, capacity and database locks for 503 and local errors for 500. Check the independent queue even if wake-up failed.
- The worker interval controls queue scans. Normal follow-up is one minute for pending or unknown, one hour for negative results, disputes or refunds and six hours for confirmed payments. Failures back off from ten seconds to an hour. Callback wake-ups respect minimum spacing. A 120-second read lease can expire after interruption. Never reset a write claim to expedite recovery.

<a id="topic-3"></a>

## Investigate a payment

![Offline example of the administrator register with a fictitious order](images/bot-payments.png)

1. Open `/admin` → **Платежи** or enter from the customer profile. Pages show up to 15 newest first. Under **Поиск платежей** enter the numeric Telegram ID, or `#` or `№` followed by the full 32-character hexadecimal order ID. An eight-character hexadecimal prefix or a positive decimal number up to 19 digits also works after the sign. Current numbers match prefixes, archived numbers match exactly. Confirm the full order and owner before acting. A Platega UUID is a separate identifier.
2. Select the order, then **Подробнее** and **История событий**. Compare frozen principal, discount, actual received amount including fees, provider reference, payment, manual decision, panel outcome and notification separately. Filters overlap. A fulfilled order under **Исполненные** may also need review under **Нужна проверка** or **Возвраты и споры**. Inspect **Ожидают оплаты** and **Закрытые** for timing issues.
3. **Обновить** reads local records. **Проверить оплату** requests a rate-limited provider check. Allow the worker to finish and refresh. For a lost creation response, obtain the transaction UUID independently from the merchant, open **Сверить транзакцию** for that specific order, enter the UUID once and inspect the match. A match can bind a transaction without restoring the checkout URL. Refused or missing matches require external investigation.
4. If payment is proven but access is missing, compare the selected panel identity, current offer mapping, expiry, quota and counters with the order. Use **Повторить исполнение** only when offered for a verified, unapplied native order. Once a send has been claimed this path reads the saved target only. Uncertain or mismatched results require manual review. Never clear a database flag or resend the command. Check [application evidence](paid-order-lifecycle.md) first.
5. **Выдать вручную → Выдать без оплаты** is a separate, audited authorization for eligible positive orders. Use only after an authorized service decision. It stops further billing, creates no cash receipt and cannot resolve an unknown invoice creation or dispute. It must never stand in for proof of payment. A later receipt stays with the same order. Free changes use their own confirmation. Treat a positive manual grant as an explicit decision to activate the selected service, including a disabled card. Schema 69 awards no referral credit for the grant alone. A later verified payment for that completed order can qualify once while the program is active. Do not send access again.

<a id="topic-4"></a>

## Cancellation, expiry and late confirmation

| Situation | What to do and expect |
| --- | --- |
| Proven unsent, positive order still holding its place | Use **Закрыть счёт → Подтвердить закрытие** only after review. Local closure releases just its hold when creation was never claimed and no reference exists. |
| Customer or administrator closes an issued unpaid invoice | Confirm **Закрыть счёт** to release this reservation immediately. A replacement can be issued. The provider may still accept the old URL. Never pay both. Keep reconciling the old reference. |
| Link expired, `FAILED`, `EXPIRED` or timeout | Keep the order and investigate. The advisory deadline cannot prove non-payment. An independent current `CANCELED` without verified money, contradictory totals, unresolved dispute or newer signal can close the unpaid order. A staff negative lookup alone is insufficient. |
| Late `CONFIRMED` after cancellation | Keep both facts. Verified money creates one obligation on the original order. Check a replacement independently. A second paid renewal must satisfy [strict sequencing rules](settlement-and-renewal.md). Never discard a receipt. |
| Remaining term ended before dispatch of a change | The free change closes without editing access. A paid change remains under review for a verified refund. Never extend the original term by guessing. |

<a id="topic-5"></a>

## Refunds and disputes

**There is no command to refund money through the bot.** Handle the monetary decision through authorized merchant procedures. Verify the provider's final record and then review the corresponding order. Existing access is not revoked solely because of a dispute.

| Checked evidence | Effect and follow-up |
| --- | --- |
| `DISPUTED` or contradictory data | Suspend new fulfillment, including manual authorization. Keep evidence even before the first receipt. A later confirmation or partial refund cannot by itself resolve a dispute. Compare the independent merchant record. |
| `PARTIALLY_REFUNDED` | Require a receipt, identical charge and an exact cumulative `refundedAmount` in RUB strictly between zero and gross. For 100 RUB received, cumulative 20 then 35 records 20 then 15. A repeated 35 adds zero. Keep service and referral credit. After an operator recheck wait for a later matched read. |
| `CHARGEBACKED` | Only a verified cumulative full gross return including buyer fee qualifies as full. Missing, excessive, decreasing or fractional-kopeck totals require review. Do not equate an unfamiliar provider label with this state. |
| Verified full return before send or with definite recorded rejection | Close as refunded before service, preserve evidence and release only this hold. Stop unsent issuance. Without successful delivery there is no new referral credit. |
| Send started, result unknown | Keep the hold and reconcile the original command, response and readback. A matching card can help recover service. Missing acknowledgment still prevents automatic reversal. |
| Full return after proven application | A reversible sole acquisition can be disabled. A reversible final renewal or change can restore prior terms with current usage preserved. Later rights, reset, owner mismatch, ambiguous traffic or missing evidence require a separate authorized review. Confirm the correction and readback. No customer card is deleted by this correction. |

<a id="topic-6"></a>

## After restart

Preserve the application, database and credential set together. Start one instance and let durable reads resume. Open the same order, compare event times and refresh the [subscription](customer.md). Application, node propagation and message delivery are independent. If the paid card is correct but the notification is uncertain, investigate the delivery record. Do not provision again. A verified full reversal suppresses pending delivery but cannot retract a sent message. Follow [recovery](payment-recovery.md), [queue timing](provider-reconciliation.md) and [operational rollback](operations.md) for unresolved cases. No live merchant validation follows from offline examples.
