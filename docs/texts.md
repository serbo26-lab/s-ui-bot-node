# Menus, templates and instructions

[English](texts.md) | [Русский](texts.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Change the menu](#topic-1)
1. [Edit and publish](#topic-2)
1. [Available fields](#topic-3)
1. [Traffic units after editing](#topic-4)
1. [FAQ and subscription help](#topic-5)
1. [Information and contacts](#topic-6)
1. [Upgrade without losing edits](#topic-7)
<!-- /contents -->

A configured administrator opens `/admin` → **Интерфейс и тексты** in a private chat. Stock controls are in Russian. This guide covers F02–F06, F09 and the text part of F28. Use [the customer view](customer.md) for a final check. The illustration is an offline screen catalog example.

![Offline text directory](images/bot-texts.png)

<a id="topic-1"></a>

## Change the menu

1. Open **Главное меню**. Select one entry and check its proposed state. Use **Сохранить** or **Отменить изменения**. If the preview is stale, reopen it before deciding. **Показать моё меню** previews the administrator's own current menu without creating a test or order.
2. Use `/menu` after leaving an input. It replaces the reply keyboard and ends unsaved input. `/start` also shows the current welcome. Old keyboards may persist on other devices. The bot checks current policy again on entry.
3. For a maintenance break consider **Покупка подписки**, **Продление подписки**, **Смена тарифа** and **Тестовый доступ** separately. These affect new actions. Never assume that old invoices, active access or paid work stopped. There is no menu switch for administrator rights.
4. Hiding **Мои подписки**, **Мой профиль**, **Поддержка** or **FAQ** hides the main entry. Authorized contextual links may still work. Turning off **Информация** or **Telegram-прокси** blocks the section even from old buttons. Previously distributed URLs may still work externally. Check [policy details](feature-policy.md).

<a id="topic-2"></a>

## Edit and publish

Open **Приветствие** directly or use **Тексты разделов → Приветствие**. Try a short draft such as `Welcome to {bot_name}!`. This variable uses the verified bot display name.

1. Use **Показать шаблон**, then **Изменить текст**. Send one message using Telegram's formatting tools and links. Keep braces and variable names intact. Format the entire placeholder or leave it plain. Markdown and HTML source are not interpreted as markup. Native client message limits still apply.
2. Compare **Показать результат** and **Показать шаблон**. For a long text use **Читать дальше** and **Предыдущая часть**. Examples are synthetic. Preview never sends to customers. The old text remains published. If rendering fails, check spelling, unsupported legacy variables, formatting boundaries and current data availability. Copy the draft privately before abandoning it.
3. Choose **Изменить ещё раз**, **Отменить изменения** or the specific save button, e.g. **Сохранить приветствие**. Confirm an empty welcome via **Убрать приветствие** and save to show only the menu prompt on `/start`. If a form expires (at most one hour, possibly earlier) or another editor saves first, reopen and compare the latest text. Check the published result before repeating a save after a lost response.

<a id="topic-3"></a>

## Available fields

Limits are UTF-16 units. Some emoji take two or more. The [registry](../src/sui_bot/content/templates.py) provides 37 entries, including 19 grouped texts. Each grouped text must be nonempty and contain **every declared variable exactly once**. Use braces as shown. A dash means no variables.

| Under Тексты разделов | Limit | Fields |
| --- | ---: | --- |
| Покупка → Выбор тарифа, Нет доступных тарифов, Продление и смена тарифа | 450 each | — |
| Мои подписки → Нет подписок | 450 | — |
| Мои подписки → Карточка подписки | 900 | `{name}`, `{offer}`, `{status}`, `{expiry}`, `{remaining}`, `{traffic}`, `{lifetime}`, `{ip_limit}`, `{active_ips}`, `{pending}` |
| Профиль и приглашения → Мой профиль | 900 | `{actor}`, `{name}`, `{date}`, `{discount}` |
| Профиль и приглашения → Приглашения и скидка | 900 | `{mode}`, `{invited}`, `{qualified}`, `{discount}`, `{first}`, `{step}`, `{cap}`, `{link}`, `{people}` |
| Поддержка → Тема в старых формах, Новое обращение | 450 each | — |
| Результаты операций → Подписка оформлена, Платёж принят, Счёт закрыт, Бесплатная смена, Полный возврат, Ручная выдача, Возврат до выдачи доступа, Срок истёк до смены тарифа, Бесплатная смена отменена, Счёт скрыт в боте | 450 each | — |

- Outside the groups, **Приветствие**, **Описание раздела «Информация»**, **Описание обратной связи** and **Telegram-прокси** accept optional `{bot_name}`. **Описание тестового доступа** has no variables. All five allow an explicit empty value and have a 32,768-unit editor limit.
- **Напоминания** has eleven nonempty templates up to 32,768 units. Four warnings and expiry for each of paid and trial access plus trial expiry with paid access. Supported variables are `{subscription_name}`, `{tariff}`, `{expires_at}`, `{remaining}` and `{bot_name}`. Change scheduling and enablement [separately](service-desk.md). A preview sends nothing.
- The two fixed document URLs under **Информация и контакты** accept up to 2,048 units and no variables. Other buttons, errors, transaction logic and arbitrary SQL keys cannot be edited through this registry.

<a id="topic-4"></a>

## Traffic units after editing

**Changing the wording can change the unit convention.** The renderer compares the exact text with the packaged default. Formatting alone retains adaptive units. Even a small wording change can make a numeric replacement lose its unit. Preview before saving.

- Standard size fields select bytes, KiB, MiB or GiB using powers of 1024. The Russian labels are Б, КБ, МБ and ГБ. A contractual quota keeps enough digits to recover the exact byte count. Usage is compact and rounded for display. Neither changes the stored counters or billing.
- In **Карточка подписки**, `{lifetime}` in a custom text becomes a **number in GiB**. Include the unit once. A synthetic 5 MiB counter in a default example gives 5 МБ in a stock field and 0,0049 in a numeric one. The example may differ if locally customized. The preview below is a custom English wording with all ten slots.

```text
{name} · {offer}
Status {status}
Ends {expiry} · {remaining}
{traffic}
Lifetime usage {lifetime} GiB
IP limit {ip_limit} · active {active_ips}
{pending}
```

- `{traffic}` is an independently rendered line. Do not suffix the whole line. Its nested `access.traffic.finite` template controls `{used}`, `{limit}` and `{graph}`. The editor cannot change that inner template. Custom resources supplying it must label both numeric GiB fields. Custom contractual limits can need up to ten decimal places to preserve a native quota. The [period editor](offers.md) accepts up to nine fractional digits.

<a id="topic-5"></a>

## FAQ and subscription help

1. Open **Страницы FAQ**. Choose the parent and **Добавить раздел**. Send a one-line **Название**, then **Текст раздела** in one formatted message. Use **Убрать текст** to leave a navigation page. Alternatively use **Добавить ссылку** with a title and **Адрес ссылки** (full `https://`, `http://` or `tg://`). Check the destination independently before publication.
2. Review and choose **Сохранить и опубликовать**. In **Настройки раздела**, **Выше** and **Ниже** move one place including hidden pages and links. **Скрыть раздел** hides descendants without changing their own flags. Use **Показать раздел** and check every ancestor if a child is still missing.
3. For a connection guide, open **Инструкции в подписках**. Choose published pages in display order. Tap again to deselect. **Снять выбор** clears the proposed selection. Use **Проверить выбор → Сохранить и опубликовать**. The route selector **К каким разделам привязать страницы FAQ?** binds a page to a registered destination separately. Verify visibility and return to the same subscription as a customer.
4. On conflict, copy the draft, cancel and reopen the changed tree. Hide first if unsure. **Удалить раздел…** includes all descendants and assignments. **Настройки FAQ → Очистить весь FAQ…** also empties the root. Both require explicit confirmation and have no in-app undo. Back up before destructive changes. See [FAQ administration](faq-management.md).

<a id="topic-6"></a>

## Information and contacts

1. Under **Информация и контакты** set **Политика конфиденциальности** and **Пользовательское соглашение** independently. Enter one plain HTTP or HTTPS address, inspect the preview and save. Use **Убрать адрес** and confirm to hide a document button. The bot does not host or fetch these documents.
2. For other destinations use **Кнопки со ссылками → Добавить кнопку**. Enter a one-line label up to 64 UTF-16 units and a validated HTTP, HTTPS or Telegram URL up to 2,048 units without credentials or spaces. Confirm the preview. Up to 32 ordered entries can be renamed, moved, hidden or removed. Removing a button leaves the external content intact.
3. Set public contacts in [configuration](install.md) under `[public_contacts]` and restart after checking the file. Keep personal staff identities private. Toggle **Видимость обратной связи** separately from **Видимость раздела**. The section starts hidden. An enabled feedback screen with no public contacts reports that none are specified. Use `/menu` to verify the customer path. See [information](information.md).

<a id="topic-7"></a>

## Upgrade without losing edits

Stop writers, back up SQLite, wheel, configuration and source content file. Rehearse [synchronization](stock-upgrade.md) twice on an isolated copy with the matching package. `sync-content` **writes** migrations and content. Keep the original configured file for the first pass. Only proven old stock values are upgraded. An edited revision, formatting change, empty or deleted entry, active draft, unknown source or file override can require preservation or review even if the words look standard. Review decisions privately. On the second unchanged pass expect no additions or updates. Compare entity offsets and samples, then check `/start`, the card, FAQ and reminders. If anything drifted, restore the matched set before enabling intake. Do not delete rows or reset revisions to force an upgrade.
