# Установка Telegram-бота в Linux

[English](install.md) | [Русский](install.ru.md)

<!-- navigation -->
[Начало](../README.ru.md) · [Документация](index.ru.md)
<!-- /navigation -->

<!-- contents -->
**Содержание**

- [1. Выбор режима](#topic-1)
- [2. Подготовка учётных записей и файлов](#topic-2)
- [3. Сборка и установка wheel](#topic-3)
- [4. Автономное начало работы](#topic-4)
- [5. Подготовка единственного процесса опроса](#topic-5)
- [6. Проверка перед открытием продаж](#topic-6)
<!-- /contents -->

> **Схема 69.** [Исправление реферального учёта](https://github.com/serbo26-lab/s-ui-bot-node/pull/109) меняет правила новых начислений. Перед переходом с версии 68 сохраните проверенный снимок и прежнее приложение вместе. Для отката восстановите оба. Никогда не открывайте обновлённую БД старым wheel.

Используйте один процесс опроса, одну закрытую БД SQLite и отдельную учётную запись бота в Telegram. Инструкция рассчитана на бот 0.1.0, схему 69, Python 3.14.10 и [согласованные панель и интерфейс](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.ru.md). Начните с чистого сервера Debian 13 amd64 с systemd. Проверить wheel и автономную миграцию можно без внешней учётной записи. Оба режима опроса выполняют реальные действия.

<a id="topic-1"></a>

## 1. Выбор режима

| Задача | Команда | Что потребуется и что произойдёт |
|---|---|---|
| Автономная подготовка | `sui-bot initialize` | Корректный TOML, доступная для записи БД, файл текстов. Применяет миграции, проверяет активацию, синхронизирует тексты и инициализирует мониторинг. Не опрашивает Telegram, панель и провайдера |
| Отчёт об обновлении текстов | `sui-bot sync-content` | Те же изменения с отчётом JSON. Сначала сделайте резервную копию |
| Ограниченный приём в Telegram | `python -m sui_bot.prototype` | Отдельный тестовый токен, ожидаемый ID, совпадающий `SUI_BOT_TEST_BOT_ID`. Допускаются администраторы и участники из необязательного списка `test_users`. Панель и провайдера можно не подключать |
| Служба | `sui-bot serve` | Действующий бот Telegram, администраторы, доступы к панели и Platega. Тестовая переменная и участники исключены. Обычные пользователи могут обращаться в личном чате |

> **Тестовый процесс работает с реальными системами.** Он отправляет сообщения в Telegram. Даже без интеграций возможна загрузка сохранённых публичных источников по HTTPS. Одной панели достаточно для выдачи по ранее оплаченным заказам, сверки прав и изменения клиентов. Условная запись позволяет очищать пробные доступы и удалять неподтверждённые управляемые ссылки. При настройке провайдера возможна обработка финансовых событий. Изолируйте исходящие соединения и используйте одноразовые данные. Не запускайте второй процесс с действующим токеном. Локальные блокировки действуют в пределах одного сетевого пространства имён Linux.

<a id="topic-2"></a>

## 2. Подготовка учётных записей и файлов

Начните с локальной подготовки. Внешние реквизиты нужны только на шаге 5.

От root в `/` проверьте, что учётная запись и каталоги ниже свободны. Для существующей установки перейдите к [обновлению и восстановлению](operations.ru.md). В примере uv устанавливается в отдельное окружение системного Python, а Python 3.14 устанавливает uv. До установки проверьте доверенный источник пакета и версию. Предусмотрите место для обоих окружений, двух версий кода, SQLite, WAL, пробного восстановления и резервных копий.

```bash
cd /
set -euo pipefail
apt-get update
apt-get install ca-certificates curl jq git python3-venv sqlite3 unzip
if id sui-bot >/dev/null 2>&1; then exit 1; fi
for dir in /opt/sui-tools /opt/sui-bot /etc/s-ui-node-bot /var/lib/sui-bot; do
  test ! -e "$dir"
done
umask 022
python3 -m venv /opt/sui-tools
/opt/sui-tools/bin/pip install uv==0.13.9
useradd --system --user-group --home-dir /var/lib/sui-bot --no-create-home --shell /usr/sbin/nologin sui-bot
install -d -o sui-bot -g sui-bot -m 0700 /opt/sui-bot /etc/s-ui-node-bot /var/lib/sui-bot
cd /opt/sui-bot
runuser -u sui-bot -- env HOME=/var/lib/sui-bot /bin/bash --noprofile --norc
```

<a id="topic-3"></a>

## 3. Сборка и установка wheel

Продолжайте в открытом сеансе служебного пользователя в `/opt/sui-bot`. При необходимости используйте аутентифицированное получение исходников. Храните данные доступа к репозиторию вне установки. Используйте чистое дерево и зафиксированные версии зависимостей. Не переносите виртуальное окружение между машинами.

```bash
set -euo pipefail
umask 077
export PATH="/opt/sui-tools/bin:$PATH"
cd /opt/sui-bot
uv python install 3.14.10
git clone --no-checkout https://github.com/serbo26-lab/s-ui-bot-node.git app
cd app
git switch --detach 1cfbc205caef4b4ec49939fe7fb3ad2083c63537
changes=$(git status --porcelain) || exit 1
test -z "$changes" || exit 1
echo 'a904409a7086a93ea4277378cd2597ca5a5167b8c4234321ac6e3e6b11e21e50  uv.lock' | sha256sum --strict -c -
uv sync --frozen --no-dev --no-install-project --python 3.14.10
uv build --wheel --out-dir dist
sha256sum dist/*.whl
```

Можно пропустить последние две команды и скачать wheel со страницы [CI в main](https://github.com/serbo26-lab/s-ui-bot-node/actions/workflows/ci.yml?query=branch%3Amain+event%3Apush). Найдите успешную сборку именно этого коммита. Если установлен GitHub CLI, в закреплённой версии выполните `gh run list --repo serbo26-lab/s-ui-bot-node --workflow ci.yml --commit "$(git rev-parse HEAD)" --event push --status success --json databaseId,url,headSha`. Откройте полученный URL, сверьте полный SHA и выберите в Artifacts архив `s-ui-node-bot-` с полным SHA на конце. Проверенный ZIP хранится до 2027-03-20 по UTC. В CI использованы Python 3.14.11 и uv 0.13.14. В примере автономного восстановления использованы Python 3.14.10 и uv 0.13.9. Для этой загрузки проверьте SHA-256 `ac659566b67d0760c9efd0f8770a54c5105179efca35345058c737b2ee6a58e1`, распакуйте в новый каталог `dist`, выполните `(cd dist && sha256sum --strict -c SHA256SUMS)` и `cmp uv.lock dist/uv.lock`. Сумма проверенного wheel — `15d6fddff51fbdecbcc9e386d70650cda6c379ecb18dd8b658bb01e3b70b86eb`. Если срок хранения истёк, используйте сборку выше. Сохраните сведения об исходниках и сумму своей сборки. При необъяснимом расхождении остановитесь.

```bash
uv pip install --no-deps dist/*.whl
uv pip check
.venv/bin/python -V
.venv/bin/sui-bot --help
.venv/bin/python - <<'PY'
from importlib.resources import files
from pathlib import Path
assert files("sui_bot").joinpath("resources/ru.json").read_bytes() == Path("resources/prototype.ru.json").read_bytes()
PY
```

<a id="topic-4"></a>

## 4. Автономное начало работы

В сеансе `sui-bot` в `/opt/sui-bot/app` ожидаются Python 3.14, доступная справка и отсутствие расхождений в зависимостях и ресурсах. В закрытом редакторе при `umask 077` создайте `/etc/s-ui-node-bot/service.toml`. Полная конфигурация ниже использует вымышленные значения. Для автономной работы файлы токенов могут отсутствовать. Создайте их до запуска опроса. Замените оба ID, URL, контакты и пути своими. Ненужные необязательные таблицы исключите. Переменную `SUI_BOT_CONFIG_DIRECTORY` задавайте до импорта пакета только при смене доверенного каталога конфигурации.

```toml
database = "/var/lib/sui-bot/state.sqlite"
content_file = "/opt/sui-bot/app/resources/prototype.ru.json"
timezone = "Europe/Moscow"

[telegram]
expected_bot_id = 123456789
administrators = [987654321]
token_file = "/etc/s-ui-node-bot/telegram"

[panel]
key = "primary"
api_url = "https://panel.example.test:2095/app/apiv2"
token_file = "/etc/s-ui-node-bot/panel"
timeout_seconds = 15
conditional_client_writes = false

[payments.provider]
api_url = "https://api.platega.io/"
merchant_id_file = "/etc/s-ui-node-bot/merchant"
secret_file = "/etc/s-ui-node-bot/provider"
timeout_seconds = 15

[payments.worker]
interval_seconds = 5
batch_size = 8
wake_limit = 256

[payments.http]
bind_host = "127.0.0.1"
port = 18766
path = "/payments/platega"
request_timeout_seconds = 20
max_inflight = 16
busy_timeout_ms = 3000

[source_trust]
native_feeds = []
local_downloads = []

[public_contacts]
email = "help@example.test"
```

| Параметр | Проверка и действие |
|---|---|
| Верхний уровень | Абсолютные пути к БД и файлу текстов. Часовой пояс IANA для дат, отчётов и напоминаний. Неизвестные параметры отклоняются |
| `telegram` | Положительные целые ID, хотя бы один администратор. Токен должен соответствовать ожидаемому ID. Для теста создайте отдельный TOML |
| `panel` | Постоянный локальный ключ, корневой URL HTTPS с путём панели и окончанием `/apiv2`, без параметров запроса и данных доступа. Тайм-аут больше 0 и не более 60 секунд. Используйте обычную запись до [проверки условной](panel-contract.ru.md) |
| `payments.provider` | Корневой URL HTTPS без параметров запроса. В отдельных файлах UUID продавца и секрет из 1–1024 печатных символов ASCII без пробелов. Тайм-аут больше 0 и не более 60 секунд |
| `payments.worker` | Повторная сверка каждые 1–60 секунд, пакет 2–32, предел пробуждения 1–4096. Без таблицы действуют стандартные значения |
| `payments.http` | Необязательно. Для службы нужен локальный адрес обратной петли, порт 1–65535 и абсолютный путь как в примере. Тайм-аут больше 0 и не более 25 секунд, 1–64 одновременных запроса, ожидание БД 1–5000 мс строго меньше тайм-аута. См. [Platega](payments.ru.md) |
| `source_trust` | Два независимых списка URL до 64 записей каждый. `local_downloads` разрешает перечисленные загрузки по HTTP, `native_feeds` — передачу источника панели. Изучите [внешние источники](external-sources.ru.md) до включения условной записи |
| `public_contacts` | Необязательные публичные адрес почты и/или `telegram_username` без `@`. Для имени нужны 5–32 латинские буквы, цифры или подчёркивания, первый символ — буква. Не подставляйте контакты сотрудников по их ID |

Начинайте с **пустого** пути БД. Для обновления сначала пройдите [миграцию стандартных текстов](stock-upgrade.ru.md). Обе команды бота ниже могут писать в SQLite. Ожидаются схема 69 для закреплённого wheel, `ok`, отсутствие ошибок внешних ключей, ненулевое число текстов и отсутствие неожиданных обновлений на втором проходе. При ошибке сохраните файлы, проверьте владельца, время, типы TOML и файл текстов. При расхождении суммы миграции или записи активации остановитесь.

```bash
cd /opt/sui-bot/app
umask 077
cfg=/etc/s-ui-node-bot/service.toml
chmod 0600 "$cfg"
.venv/bin/sui-bot initialize --config "$cfg"
.venv/bin/sui-bot sync-content --config "$cfg"
db=/var/lib/sui-bot/state.sqlite
test -s "$db"
integrity=$(sqlite3 -bail -readonly "$db" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$db" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
sqlite3 -bail -readonly "$db" 'SELECT max(version) FROM schema_migrations; SELECT count(*) FROM content;'
```

<a id="topic-5"></a>

## 5. Подготовка единственного процесса опроса

Выполните шаги 2–4 без секретов Telegram, панели и продавца. Не запускайте опрос. Для совместной работы проверьте значения TOML и только теперь получите реквизиты. Для ограниченного теста пропустите реквизиты службы и используйте только `test-telegram` с отдельным профилем ниже.

1. Найдите в Telegram официальный **@BotFather**, проверьте его подлинность, выполните `/newbot` и задайте отображаемое и уникальное имена по подсказкам. Сразу сохраните токен в закрытом менеджере паролей. Цифры до двоеточия — ожидаемый ID бота. При запуске он сверяется с `getMe`. При утечке отзовите токен в BotFather и замените закрытый файл при остановленном приёме.
2. Получите **числовой ID** каждого администратора из доверенного обновления Telegram от этого человека. Для нового бота без вебхука и опроса попросите только будущего администратора отправить согласованное личное сообщение. В своём закрытом клиенте Bot API вызовите [getUpdates](https://core.telegram.org/bots/api#getupdates), прочитайте `message.from.id` нужного обновления, независимо сверьте личность и защитите ответ. Токен не должен попасть в историю браузера, журналы запросов и аргументы команд. Повторите для тестовых участников. Имена пользователей меняются. Для работы в поддержке нужны права администратора. Участник теста таких прав не получает.
3. Для службы откройте в панели **Администраторы → Токен → Добавить**. Задайте описание и срок в целых днях (0 для бессрочного доступа). Сохраните полное значение в защищённом хранилище. Если выделенный файл токена уже создан, используйте его. Получите реквизиты продавца в согласованной учётной записи Platega. Убедитесь в отсутствии второго процесса опроса и webhook Telegram. Входящий публичный доступ через отдельный HTTPS-прокси нужен только для дополнительного обработчика Platega.

От имени `sui-bot` в Bash без записи сеанса определите эту функцию. По запросу введите одно значение без кавычек. Существующий непустой закрытый файл этого владельца используется повторно. Неожиданные файлы и права проверьте отдельно. Для ограниченного теста вместо вызовов для службы выполните `save_once test-telegram`.

```bash
set +x
set -euo pipefail
umask 077
save_once() (
  set -eC
  path=/etc/s-ui-node-bot/$1
  test ! -L "$path"
  if test ! -e "$path"; then
    read -r -s -p "$1: " value
    printf '\n'
    test -n "$value"
    printf '%s\n' "$value" > "$path"
    unset value
  fi
  test -f "$path"
  test -s "$path"
  test -O "$path"
  mode=$(stat -c %a "$path")
  test "$mode" = 600
)
```

Для службы выполните команду один раз.

```bash
save_once panel
```

Сразу [проверьте чтение API панели](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.ru.md#topic-1) от имени `sui-bot` с тем же файлом. Успешный ответ должен содержать массив клиентов. При любой ошибке остановитесь. До повтора проверьте URL, цепочку доверия, права файла, срок и владельца токена. Для проверки не выпускайте и не записывайте второй токен. Затем выполните оставшиеся команды и снова проверьте TOML службы.

```bash
save_once telegram
save_once merchant
save_once provider
```

При любой ошибке оставьте опрос остановленным. Проверьте локальные файлы без вывода секретов, повторите конкретную проверку и выйдите из оболочки службы перед переходом к root. При ошибке запуска выполните `systemctl stop sui-bot` и до повтора изучите закрытый журнал.

### Ограниченный тест

Сохраните этот **отдельный** минимальный пример как `/etc/s-ui-node-bot/test.toml` в режиме 0600. Замените три вымышленных ID. Используйте отдельную БД и запишите в `test-telegram` токен специально созданного тестового бота. До запуска проверьте разрешённые исходящие соединения, отсутствие вебхука и второго владельца. Для совместной проверки добавьте таблицу `panel` с отдельным токеном лабораторной панели. Подключайте провайдера только для разрешённого изолированного сервиса.

```toml
database = "/var/lib/sui-bot/test.sqlite"
content_file = "/opt/sui-bot/app/resources/prototype.ru.json"
timezone = "Europe/Moscow"

[telegram]
expected_bot_id = 123456789
administrators = [987654321]
test_users = [42]
token_file = "/etc/s-ui-node-bot/test-telegram"
```

Следующую команду запускайте в активном терминале только при готовности к реальной работе с Telegram. Подставьте числовой ID тестового бота. Проверьте `/start` и `/admin` в личном чате, остановите процесс сочетанием Ctrl+C и дождитесь завершения. Выйдите из сеанса служебного пользователя командой `exit`.

```bash
cd /opt/sui-bot/app
SUI_BOT_TEST_BOT_ID=123456789 .venv/bin/python -m sui_bot.prototype \
  --config /etc/s-ui-node-bot/test.toml
```

### Штатная служба после разрешения запуска

От root сохраните следующий текст в `/etc/systemd/system/sui-bot.service` с владельцем root и режимом 0644. Установленный через uv Python должен оставаться доступен служебному пользователю. В этой схеме его домашний каталог — `/var/lib/sui-bot`. Храните окружение по пути сборки. Если для сверки используется только опрос, таблицу приёма уведомлений можно исключить.

```ini
[Unit]
Description=S-UI Nodes Telegram bot
Wants=network-online.target
After=network-online.target
StartLimitBurst=3
StartLimitIntervalSec=300

[Service]
Type=simple
User=sui-bot
WorkingDirectory=/opt/sui-bot/app
ExecStart=/opt/sui-bot/app/.venv/bin/sui-bot serve --config /etc/s-ui-node-bot/service.toml
Restart=on-failure
RestartSec=20
TimeoutStopSec=90
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/sui-bot
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
```

Выполняйте из `/` от root только после проверки ожидающих заказов и доставок. Служба может применить миграции до отказа Telegram при проверке учётной записи. Сохраняйте имеющиеся данные перед **любым** запуском. При ошибке прекратите попытки перезапуска командой `systemctl stop sui-bot`. Проверьте владельца файлов, пути, тестовую переменную, вебхук и отсутствие второго процесса. Не удаляйте ожидающие обновления ради запуска.

```bash
cd /
systemd-analyze verify /etc/systemd/system/sui-bot.service
systemctl daemon-reload
systemctl start sui-bot
systemctl is-active sui-bot
systemctl show sui-bot -p MainPID -p NRestarts
journalctl -u sui-bot -n 50 --no-pager
```

<a id="topic-6"></a>

## 6. Проверка перед открытием продаж

Проверьте разрешённый личный чат, вход администратора и отказ в администрировании обычному участнику, затем обновите сведения о [первом тарифе и группе панели](offers.ru.md). Сверьте подписку клиента с вручную указанными метками и повторите чтение после перезапуска. Активная служба сама по себе не подтверждает доступ к платёжной системе. Отдельно проверьте [платежи](payments.ru.md) и [поддержку](support.ru.md). После приёмки выполните `systemctl enable sui-bot`. Для штатного перезапуска используйте `systemctl restart sui-bot`. Повторите проверки и сопоставьте незавершённые доставки. Откат, перенос данных и вывод из эксплуатации описаны в [руководстве по эксплуатации](operations.ru.md). При признаках второго владельца или неизвестном результате внешней операции остановитесь.
