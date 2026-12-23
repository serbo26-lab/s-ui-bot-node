# Обслуживание, восстановление и вывод бота из эксплуатации

[English](operations.md) | [Русский](operations.ru.md)

<!-- navigation -->
[Начало](../README.ru.md) · [Документация](index.ru.md)
<!-- /navigation -->

<!-- contents -->
**Содержание**

1. [Согласованная резервная копия](#topic-1)
1. [Репетиция обновления и восстановления](#topic-2)
1. [Откат и удаление](#topic-3)
<!-- /contents -->

При сбое связи с панелью в закрытом журнале появится код события. `panel_connect_error` означает сбой установки соединения, `panel_connect_timeout` — истечение времени подключения, `panel_pool_timeout` — истечение ожидания места в пуле. Для чтения, записи, общего срока запроса и прочих ошибок транспорта предусмотрены `panel_read_timeout`, `panel_write_timeout`, `panel_deadline` и `panel_transport_error`. По общему сроку нельзя определить этап сбоя. Сопоставьте частоту событий с нагрузкой и состоянием обработчиков. Если результат записи неизвестен, нужна сверка. Не включайте запись запросов в журнал.

Для штатного транспорта суффикс общего срока уточняет последнюю наблюдавшуюся стадию. `_before_io` означает отсутствие события ввода-вывода, `_connect` — установку TCP или TLS, `_write` — отправку, `_read` — получение ответа. Первая стадия включает возможное ожидание места в пуле. По ней одной нельзя подтвердить исчерпание пула.

Используйте [схему установки](install.ru.md) и Bash от root из `/` на машине бота. На всех серверах в совокупности должен работать один процесс опроса. Даже при активной службе возможны ожидающие платежи и доставки. В закрытой консоли проверьте `systemctl show sui-bot -p ActiveState -p NRestarts` и `journalctl -u sui-bot --since today --no-pager`. Сверьте административные отчёты, давние проблемные операции, запланированные напоминания, предупреждения обработчиков и фактические события провайдера. Оставьте журналирование запросов выключенным.

<a id="topic-1"></a>

## Согласованная резервная копия

Для нескольких запоздалых продлений сопоставьте каждый заказ с его квитанцией, применением и добавленным сроком. Не восполняйте недостающие дни повторной отправкой прежней команды. См. [сверку продлений](settlement-and-renewal.ru.md).

1. Приостановите новые продажи и ручные изменения. В закрытом журнале запишите последнее подтверждённое событие провайдера, нерешённые споры, неисполненные заказы, попытки доставки, схему, ревизию и состояние обработчиков. Обеспечьте сохранение или повторную сверку событий провайдера за время простоя. Остановите также запущенные вручную прототипы. После копирования бота подготовьте [точку восстановления панели](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/operations.ru.md).
2. Сверьте фактические TOML и службу. Исходная БД может называться по-другому. В снимке её копия получает имя `state.sqlite`. Включите в план все файлы из настроек, особые ресурсы, отдельные тестовые БД и переопределения службы. Храните зашифрованные копии вне машины с раздельным доступом к БД и секретам.

**Подготовьте каждую версию до остановки.** На сборочной машине с сетью, той же ОС, архитектурой и ABI Python работайте от имени `sui-bot` в проверенном каталоге версии. Оставьте в `dist` ровно один соответствующий wheel приложения. Сверьте его сумму с доверенной записью сборки. Храните каталог Git, файл фиксации зависимостей и исходные тексты вместе. Заранее соберите все зависимости, сохраните полную установку Python 3.14 от uv, системные пакеты и подходящий образ ОС. Временное окружение подготовки храните отдельно. Если комплект есть, проверьте его или создайте новый в отдельном каталоге.

```bash
set -euo pipefail
umask 077
kit=$PWD/dist/offline
test ! -e "$kit"
mkdir -p "$kit/wheels"
/opt/sui-tools/bin/uv export --frozen --no-dev --no-emit-project --no-header \
  --format requirements-txt --output-file "$kit/runtime.txt" >/dev/null
staging=$(mktemp -d) || exit 1
.venv/bin/python -I -m venv "$staging"
"$staging/bin/python" -m pip download --only-binary=:all: --require-hashes \
  -r "$kit/runtime.txt" -d "$kit/wheels"
(cd dist && sha256sum ./*.whl ../uv.lock offline/runtime.txt offline/wheels/*.whl > recovery.sha256)
(cd dist && sha256sum --strict -c recovery.sha256)
```

Перенесите проверенное дерево `dist` в каталог соответствующей версии, манифест храните отдельно. Сохраняйте **фактически используемую службу** со всеми дополнениями. От root в закрытой консоли изучите `systemctl cat sui-bot`, сверьте `WorkingDirectory`, `ExecStart`, первую строку запускаемого файла, файлы окружения, фактические TOML, ресурс и БД. Убедитесь, что загруженная служба соответствует работающей команде и нет неприменённых правок. Проследите все ссылки на файлы. Пример предполагает прямой запуск, абсолютные простые пути без пробелов и символических ссылок, uv в домашнем каталоге службы и секреты в `/etc/s-ui-node-bot`. Для обёртки, другого интерпретатора, внешних файлов, нестандартных дополнений или дополнительных БД сначала определите реальные пути. Добавьте в `extra` каждый дополнительный файл или каталог относительно `/` и отдельно снимите копии остальных БД SQLite. Контролируйте учётную запись службы и её файлы. Не запускайте её Python от root.

```bash
cd /
set -euo pipefail
umask 077
as_bot() { runuser -u sui-bot -- "$@"; }
app=$(systemctl show sui-bot -p WorkingDirectory --value) || exit 1
command_line=$(systemctl show sui-bot -p ExecStart --value) || exit 1
unit=$(systemctl show sui-bot -p FragmentPath --value) || exit 1
overrides=$(systemctl show sui-bot -p DropInPaths --value) || exit 1
test "$unit" = /etc/systemd/system/sui-bot.service
[[ $app =~ ^/opt/sui-bot/[a-zA-Z0-9_-][a-zA-Z0-9._-]*$ ]]
exe=$app/.venv/bin/sui-bot
[[ $command_line == *"path=$exe ; argv[]=$exe serve --config "* ]]
cfg=${command_line#*"argv[]=$exe serve --config "}
cfg=${cfg%%" ;"*}
[[ $cfg =~ ^/etc/s-ui-node-bot/[a-zA-Z0-9_-][a-zA-Z0-9._-]*\.toml$ ]]
test -x "$exe"
test ! -L "$app"
test ! -L "$unit"
test ! -L "$cfg"
py=$app/.venv/bin/python
prefix=$(as_bot "$py" -I -c 'import sys; print(sys.base_prefix)') || exit 1
[[ $prefix == /var/lib/sui-bot/.local/share/uv/python/cpython-3.14.* ]]
test -x "$prefix/bin/python3.14"
entry=$(head -n 1 "$exe") || exit 1
[[ $entry == "#!$py" || $entry == "#!$py"3* ]]
paths=$(as_bot "$py" -I - "$cfg" <<'PY'
import sys, tomllib
from pathlib import Path
data = tomllib.loads(Path(sys.argv[1]).read_text())
for name in ("database", "content_file"):
    path = Path(data[name])
    if not path.is_absolute() or path.resolve(strict=True) != path or "\n" in str(path):
        raise SystemExit(1)
    print(path)
PY
) || exit 1
mapfile -t files <<<"$paths"
db=${files[0]}
seed=${files[1]}
test -s "$db"
test -s "$seed"
test -s "$app/uv.lock"
wheels=("$app"/dist/*.whl)
test "${#wheels[@]}" -eq 1
test -s "${wheels[0]}"
(cd "$app/dist" && as_bot sha256sum --strict -c recovery.sha256)
revision=$(as_bot git -C "$app" rev-parse HEAD) || exit 1
changes=$(as_bot git -C "$app" status --porcelain --untracked-files=no) || exit 1
test -z "$changes" || exit 1
printf '%s\n' "$app" "$exe" "$cfg" "$db" "$seed" "$prefix" "$revision" "$overrides"
df -h /var /opt
install -d -m 0700 /var/backups/sui-bot-private
snap=$(mktemp -d /var/backups/sui-bot-private/point.XXXXXXXX)
printf '%s\n' "$snap"
systemctl stop sui-bot
state=$(systemctl show sui-bot -p ActiveState --value) || exit 1
test "$state" = inactive
sqlite3 -bail -readonly "$db" ".backup '$snap/state.sqlite'" || exit 1
test -s "$snap/state.sqlite"
integrity=$(sqlite3 -bail -readonly "$snap/state.sqlite" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$snap/state.sqlite" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
printf '%s\n' "$app" "$exe" "$cfg" "$db" "$seed" "$prefix" "$revision" > "$snap/layout"
as_bot git -C "$app" bundle create - HEAD > "$snap/source.bundle"
extra=()
if test -n "$overrides"; then
  read -ra drops <<<"$overrides"
  for path in "${drops[@]}"; do
    test -f "$path"
    extra+=("${path#/}")
  done
fi
tar -cpf "$snap/runtime.tar" etc/s-ui-node-bot "${unit#/}" "${prefix#/}" \
  "${app#/}/resources" "${app#/}/pyproject.toml" "${app#/}/uv.lock" \
  "${app#/}/dist" "${extra[@]}"
cp -- "$seed" "$snap/active-seed.json"
(cd "$snap" && sha256sum state.sqlite runtime.tar source.bundle layout active-seed.json > SHA256SUMS)
(cd "$snap" && sha256sum --strict -c SHA256SUMS)
```

Сохраните манифест отдельно. `.backup` учитывает зафиксированные данные WAL. При копировании одного основного файла во время записи можно их потерять. Проверьте следующие сводные показатели в исходной и восстановленной БД. Сверьте первый результат с сохранённой версией схемы (68 у предыдущей сборки, 69 после реферальной миграции). В закрытом режиме сверьте также суммы, состояния отдельных заказов и подтверждения. Совпадения количеств недостаточно.

```bash
sqlite3 -bail -readonly "$snap/state.sqlite" <<'SQL'
SELECT max(version) FROM schema_migrations;
SELECT count(*) FROM content;
SELECT count(*) FROM commercial_orders;
SELECT count(*) FROM payment_receipts;
SELECT count(*) FROM payment_adjustments;
SELECT count(*) FROM native_edit_receipts;
SELECT count(*) FROM telegram_delivery_jobs;
SQL
```

<a id="topic-2"></a>

## Репетиция обновления и восстановления

1. На отдельной машине с подходящими библиотеками ОС заблокируйте исходящие соединения. Сверьте `SHA256SUMS` с независимой записью. От root изучите архив и перенесите только доверенные файлы в новый пустой закрытый каталог владельца `sui-bot`. Задайте его абсолютный путь в `work`. От имени службы выполните команды ниже. Перед распаковкой проверьте состав архива и отвергните неожиданные пути и ссылки. При репетиции опрос не запускайте.

```bash
set -euo pipefail
umask 077
cd "$work"
sha256sum --strict -c SHA256SUMS
tar -tf runtime.tar
mkdir tree
tar --no-same-owner -xpf runtime.tar -C tree
mapfile -t layout < layout
app=${layout[0]}
cfg=${layout[2]}
db=${layout[3]}
seed=${layout[4]}
prefix=${layout[5]}
revision=${layout[6]}
test ! -e restored
git clone --no-checkout ./source.bundle restored
git -C restored switch --detach "$revision"
cmp restored/uv.lock "tree$app/uv.lock"
cmp restored/pyproject.toml "tree$app/pyproject.toml"
dist=$work/tree$app/dist
(cd "$dist" && sha256sum --strict -c recovery.sha256)
"$work/tree$prefix/bin/python3.14" -I -m venv "$work/restored/.venv"
python=$work/restored/.venv/bin/python
"$python" -m pip install --no-index --find-links="$dist/offline/wheels" \
  --require-hashes -r "$dist/offline/runtime.txt"
"$python" -m pip install --no-index --no-deps "$dist"/*.whl
"$python" -m pip check
cp -- state.sqlite rehearsal.sqlite
chmod 0600 rehearsal.sqlite
cp -- "tree$cfg" rehearsal.toml
chmod 0600 rehearsal.toml
```

2. В `rehearsal.toml` задайте в `database` и `content_file` абсолютные пути к `rehearsal.sqlite` и `active-seed.json` в этом каталоге. Сверьте исходные значения в `layout`. Файл текстов включает локальные изменения, БД сохраняет отредактированные SQL-тексты и сущности форматирования. Не раскрывайте внешние секреты. В том же сеансе выполните команды только на копии. Для подготовленной прежней БД есть отдельная [процедура активации](migration.ru.md).

```bash
set -euo pipefail
export SUI_BOT_CONFIG_DIRECTORY="$work"
cd "$work/restored"
cfg="$work/rehearsal.toml"
.venv/bin/sui-bot sync-content --config "$cfg"
.venv/bin/sui-bot sync-content --config "$cfg"
test -s "$work/rehearsal.sqlite"
integrity=$(sqlite3 -bail -readonly "$work/rehearsal.sqlite" 'PRAGMA integrity_check;') || exit 1
test "$integrity" = ok || exit 1
violations=$(sqlite3 -bail -readonly "$work/rehearsal.sqlite" 'PRAGMA foreign_key_check;') || exit 1
test -z "$violations" || exit 1
```

3. Сравните [результаты обработки текстов](stock-upgrade.ru.md), пользовательские сущности форматирования, черновики, пустые и удалённые значения, суммы миграций, финансовые итоги, историю пробного доступа и незавершённые попытки. Повторите проверки целостности и внешних ключей. На втором проходе должно быть ноль добавлений и обновлений. Не правьте журнал миграций. Если единственный снимок повреждён, остановитесь и найдите другую копию.
4. Для обновления установите новый проверенный wheel, зафиксированные зависимости и тексты в новый каталог версии. Создайте виртуальное окружение по окончательному пути. Сохраните копии текущей БД и настроенного пользовательского файла. Остановив все процессы записи, повторите проверенную миграцию на нужной БД. Согласованно измените рабочий каталог и исполняемый файл службы, а также путь текстов в TOML. При переносе восстановите данные в пустой каталог БД без старых соседних `-wal` и `-shm`. Задайте владельца `sui-bot`, права 0600 для БД и секретов, 0700 для закрытых каталогов. Старую машину всё это время держите в изоляции. После перехода A → B повторите копирование по перечитанной службе B. Сверьте версию B по `layout`, сумме wheel, ревизии Git, интерпретатору, файлу зависимостей, пути текстов и TOML. Из этого снимка восстановите B на изолированной машине с отключёнными индексами пакетов. При реальном восстановлении создайте B по записанным абсолютным путям и заново соберите там виртуальное окружение теми же автономными командами. Восстановите службу, дополнения и закрытые файлы с исходными владельцами. Перед запуском снова проверьте TOML. Не переносите готовое виртуальное окружение между путями.
5. Сверьте URL панели, доступ по токену, условный режим, разрешённые источники и ID бота Telegram. Для использования прежних идентификаторов файлов Telegram сохраните ту же учётную запись бота. Проверьте маршрутизацию уведомлений, сверьте ожидающие события, затем от root выполните `systemctl daemon-reload` и `systemctl start sui-bot`. Перед открытием проверьте единственного владельца, права администратора, чтение подписок и финансовую историю. Проверьте движение очереди и отсутствие повторных уведомлений.

<a id="topic-3"></a>

## Откат и удаление

> **При откате БД возможны потеря платежей и повторная отправка сообщений.** Сначала остановите новую версию и сохраните её состояние целиком. Сверьте с провайдером и панелью все события после снимка. Неясные результаты отправки требуют расследования. Отсутствие локальной истории не даёт оснований повторять продление, возврат или рассылку.

Восстановите вместе прежние приложение, интерпретатор, зависимости, начальные тексты, TOML, службу и проверенную БД. Повторите проверки выше. При нехватке подтверждений используйте [восстановление платежей](payment-recovery.ru.md), а для отдельно проверенного переноса исторических данных — [инструкцию по импорту](migration.ru.md).

При выводе из эксплуатации создайте и проверьте итоговую копию, урегулируйте финансовые обязательства, перенаправьте или отключите приём уведомлений и выполните `systemctl disable --now sui-bot`. Убедитесь, что процессов опроса не осталось. Перенесите файл службы за пределы путей поиска systemd, перечитайте конфигурацию systemd и сохраните данные по согласованным срокам хранения. Отзывайте выделенные доступы, только когда они уже не требуются преемнику. Удаление бота не отменяет клиентов панели или транзакции провайдера. Сохраните служебную учётную запись до решения вопроса о владельцах всех сохранённых файлов.

Штатный клиент сохраняет до четырёх соединений между запросами. Предел одновременных соединений по-прежнему четыре на транспорт. У переданного извне транспорта HTTPX собственный пул. Для сопоставимых измерений его пределы надо задать явно. Измеряйте полные действия и отдельные чтения раздельно.
