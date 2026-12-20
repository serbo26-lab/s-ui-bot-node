# Bot incident guide

[English](troubleshooting.md) | [Русский](troubleshooting.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Contain the incident](#topic-1)
1. [Startup and integrations](#topic-2)
1. [Subscription and payment FAQ](#topic-3)
1. [Messages and notifications](#topic-4)
<!-- /contents -->

<a id="topic-1"></a>

## Contain the incident

Identify the affected bot, time zone, last change and first failed step. Preserve references in a restricted incident record. Never include chat history, tokens, subscription URLs, payment details or raw HTTP logs in a public ticket. For a customer ask only for the time, the action and a safe order reference through [support](customer-support.md). Do not ask them to pay again.

For the [systemd installation](install.md), as root on the bot host from `/`, check the following privately. Adapt paths before use. The last two commands check access without reading file contents.

```sh
systemctl show sui-bot -p ActiveState -p SubState -p NRestarts -p ExecMainStatus
journalctl -u sui-bot --since '-15 minutes' --no-pager
df -h /var/lib/sui-bot
df -i /var/lib/sui-bot
runuser -u sui-bot -- test -r /etc/s-ui-node-bot/service.toml
runuser -u sui-bot -- test -w /var/lib/sui-bot
```

A running unit proves neither delivery nor settlement. If repeated starts, two pollers or uncertain ownership could produce external effects, suspend new work and stop the affected service deliberately. Preserve pending updates and evidence. A start can run migrations and resume real work. Back up first.

<a id="topic-2"></a>

## Startup and integrations

These are validation messages from the implementation. A wrapper can report a shorter failure. Diagnose the failed check without printing protected values.

| Symptom or message | Likely cause and check | Correction and proof | Stop when |
| --- | --- | --- | --- |
| `Service files must be private` or `Use absolute service paths` | Check file types, owner, mode, parent traversal and TOML paths under the service identity. | Restore the reviewed paths, restrictive permissions and writable database directory. Confirm a single stable start. | A file was exposed. Arrange rotation with its owner first. |
| `Test configuration cannot activate public intake` | Check profile, environment and `test_users`. | Use the separate approved identity and [service configuration](service.md). Verify the intended bot and administrators. | Only test credentials are available for public operation. |
| `Configure both commercial integrations before service startup` | Review panel and payment provider sections including referenced files. | Supply approved configurations. Confirm separate panel and merchant reads before opening sales. | Real merchant credentials would enter a rehearsal. |
| `Cannot acquire exclusive local intake ownership` or no Telegram updates | Check for another service or foreground prototype, other hosts, existing Telegram webhook and outbound HTTPS. | Resolve ownership with the operator. Keep one poller and verify one authorized private `/start` and `/admin`. | Another owner, pending webhook backlog or bot identity remains unclear. Never discard updates. |
| APIV2 timeout, login HTML or `invalid token` | Check DNS, TLS, base path ending in `/apiv2`, token expiry and `Token` header. HTTP 200 can contain `success=false`. | Repeat a [protected read](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.md) from the bot network. Correct routing or rotate the token. Check a known client and group, then refresh the card. | Unexpected redirect, untrusted certificate or missing required capability. Do not weaken write checks. |
| Upgrade or recovery fails | Compare revision, lock, seed, database, schema, free space and activation evidence. | Stop writers. Verify an isolated copy using [operations](operations.md). Restore a coherent set. Check content, migration history, pending payments and delivery attempts before reconnecting. | Checksums differ, source is unknown, or newer events remain unaccounted for. Do not use initialization as a repair. |

<a id="topic-3"></a>

## Subscription and payment FAQ

### Why is a manual client missing?

Compare the panel directory with detail under the configured panel key. Check one positive numeric `TGID` and an exact recognized `PLAN` in `desc`, including approved aliases. A group, username, `MANUAL=1` or old `TEST` alone cannot establish paid membership. Review [the marker example](offers.md) and [ownership rules](customer-identity.md). After owner verification correct only the wrong field through the panel, reread and check **Мои подписки**. Stop on duplicate or conflicting identities. Assigning the wrong owner can disclose access.

### The provider confirms payment. Where is access?

Open **Платежи → Подробнее → История событий** for the exact order. Separate receipt, applicability, application and notification. Check amount, currency, merchant, transaction reference, late changes and disputes. **Обновить** reads local state. **Проверить оплату** requests a provider check. For uncertain invoice creation use [transaction reconciliation](payments.md) with an independently obtained provider identifier. Never create another invoice to locate the first.

Compare the saved target with current panel identity and terms. Use **Повторить исполнение** only where offered after review. After a claimed request, recovery verifies the saved target by reading. Confirm the applied receipt, panel readback and usable subscription separately. If evidence conflicts or an external result remains unknown, stop and escalate with the order reference. Manual issue and editing SQLite cannot establish a payment.

### Why did renewal or trial conversion not change this card?

Check the exact subscription selected at review. Compare the frozen period, previous expiry, quota and expected result against the current record. A renewal, change and fresh purchase have different [settlement rules](settlement-and-renewal.md). Do not add a period manually after an uncertain response. Confirm the same identity and applied expiry before closing.

For a trial check original ID, Name, creation time, markers, expiry, retention and **reservation** time. A purchase reserved after the conversion window can create separate access. A legacy trial or a replacement with the same name lacks the new grant's evidence. Check other cards and [trial recovery](new-trials.md). Stop on identity drift, a pending grant or concurrent cleanup. Do not delete the trial to force eligibility.

<a id="topic-4"></a>

## Messages and notifications

- **An old button fails.** Check the current menu, user restriction, feature state and actor. Reopen from `/start` and retry navigation only. Verify a fresh screen. Stop before repeating a commercial action from an old screen.
- **No reminder or broadcast.** Check the saved recipient snapshot or reminder cycle, eligibility, contact, restrictions, time zone, active template and delivery record. Review **Ошибки** and **Проверки и запуски** for reminders. Correct the underlying policy and verify the next eligible delivery. A manual send is real. Never resend an uncertain or partly delivered batch. See [service administration](service-desk.md).
- **Support reply missing.** Compare ticket owner, internal notes, customer-visible messages and delivery state. Follow [operator recovery](operator.md). Verify the customer conversation before closing. Stop on ambiguous delivery or attachment visibility.

For a technically valid card with a failed connection continue to [panel diagnostics](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/troubleshooting.md).
