# S-UI Node Bot

[English](README.md) | [Русский](README.ru.md)

<!-- navigation -->
[Документация](docs/index.ru.md)
<!-- /navigation -->

Витрина, управление подписками и поддержка пользователей **S-UI Nodes** в Telegram. Бот хранит заказы, платежи, уведомления и переписку в собственной базе SQLite. [Панель](https://github.com/serbo26-lab/s-ui-node/blob/main/README.ru.md) выдаёт реквизиты подключения, назначает ноды, применяет ограничения и формирует подписки. [Веб-интерфейс](https://github.com/serbo26-lab/s-ui-frontend-node/blob/main/README.ru.md) встроен в панель.

[Установить продукт](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.ru.md) · [Настроить бота](docs/install.ru.md) · [Пользоваться подпиской](docs/customer.ru.md) · [Решить проблему](docs/troubleshooting.ru.md)

## Быстрый старт

Проверяемая связка включает бота 0.1.0, схему 68, S-UI Nodes 1.6.11 с закреплённым интерфейсом и sing-box 1.14.9. Отдельный выпуск GitHub здесь не опубликован. Бот разрабатывается независимо от старого сервиса. Перенос фактической истории и активация требуют отдельной сверки и согласования. Поставляемый интерфейс Telegram русскоязычный.

1. Для проверки сборки в чистой копии нужны Python 3.14 и uv с файлом фиксации зависимостей из репозитория. В руководстве службы используются Debian 13 amd64, systemd, один процесс опроса, закрытая база и HTTPS к Telegram, панели и Platega.

```sh
uv sync --frozen --no-dev --python 3.14
uv run --frozen --no-dev sui-bot --help
```

2. Пройдите [установку и настройку TOML](docs/install.ru.md). Для автономной инициализации новой закрытой базы используйте `sui-bot initialize --config FILE`. Команда записывает локальное состояние. Один импорт пакета не создаёт базу и не подключается к Telegram.
3. Проверьте [работу службы](docs/service.ru.md), затем [первый тариф](docs/offers.ru.md), [обработку платежей](docs/payments.ru.md) и [карточку подписки](docs/customer.ru.md). Проверяйте только в изоляции. **В обоих режимах опроса возможны реальные отправки и изменение доступа.** Для автоматической очистки тестов и сверки внешних ссылок требуются явное включение и совместимый [условный API](docs/panel-contract.ru.md).

## Интерфейс и обновления

- [Администрирование сервиса](docs/service-desk.ru.md) · [Редактор текстов и FAQ](docs/texts.ru.md) · [Инструкция оператора](docs/operator.ru.md) · [Обращения пользователей](docs/customer-support.ru.md)
- [Автономный каталог экранов](docs/screen-catalogue.ru.md) · [Тексты интерфейса](docs/interface-copy.ru.md) · [Ввод в поддержке](docs/support-input.ru.md)
- [Копирование, обновление и откат](docs/operations.ru.md) · [Сохранение правок SQL](docs/stock-upgrade.ru.md) · [Проверка расчётов](docs/settlement-and-renewal.ru.md) · [Миграция](docs/migration.ru.md)

## Проверяемая версия

[Реестр приёмки](docs/acceptance.ru.md) различает подключённые и проверенные сценарии. Перед решением о реальном использовании изучите [оставшиеся ограничения](docs/final-audit.ru.md) и [состояние реализации](docs/status.ru.md).

## Документация проекта

[Архитектура](docs/architecture.ru.md) · [Контракт панели](docs/panel-contract.ru.md) · [Поставка и проверка](docs/development.ru.md) · [Журнал реализации](docs/implementation-ledger.ru.md)

## Разработка

Прочитайте [правила репозитория](AGENTS.md). Локально запускайте проверки затронутых компонентов. Полный набор команд контроля качества и [отдельно включаемые проверки с изолированной панелью](docs/cloud-acceptance.ru.md) решают разные задачи.

```sh
uv sync --frozen --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov --cov-report=xml
```

## Авторство и лицензия

Разработано участниками [serbo26-lab/s-ui-bot-node](https://github.com/serbo26-lab/s-ui-bot-node/blob/main/README.ru.md). Распространяется на условиях [GNU GPL только версии 3](LICENSE).
