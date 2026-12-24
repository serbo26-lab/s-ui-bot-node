# S-UI Nodes · Руководства по Telegram-боту

[English](index.md) | [Русский](index.ru.md)

<!-- navigation -->
[Начало](../README.ru.md)
<!-- /navigation -->

<!-- contents -->
**Содержание**

1. [Начало работы](#topic-1)
1. [Установка](#topic-2)
1. [Администратор системы](#topic-3)
1. [Администратор сервиса](#topic-4)
1. [Оператор поддержки](#topic-5)
1. [Конечный пользователь](#topic-6)
1. [Эксплуатация и обслуживание](#topic-7)
1. [Диагностика](#topic-8)
1. [API и интеграции](#topic-9)
1. [Разработчик](#topic-10)
1. [История и технические материалы](#topic-11)
1. [Необязательный импорт истории](#topic-12)
<!-- /contents -->

Выберите руководство по своей роли. Названия кнопок соответствуют русскоязычному интерфейсу Telegram. Технические записи относятся к конкретным реализациям и проверкам. Для новой установки используйте актуальные инструкции развёртывания.

<a id="topic-1"></a>

## Начало работы

- [Где хранятся технические и коммерческие данные](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/architecture.ru.md)
- [Модули и границы ответственности бота](architecture.ru.md)
- [Знакомство с экранами панели](https://github.com/serbo26-lab/s-ui-frontend-node/blob/main/docs/interface.ru.md)

<a id="topic-2"></a>

## Установка

- [Подготовка панели, агента, группы и доступа к API](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.ru.md)
- [Создание бота, установка wheel и выбор режима запуска](install.ru.md)

<a id="topic-3"></a>

## Администратор системы

- [Запуск одной службы и защита реквизитов](service.ru.md)
- [Безопасное обращение с данными](data-handling.ru.md)
- [Управление технической записью клиента](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/administration.ru.md)

<a id="topic-4"></a>

## Администратор сервиса

- [Создание тарифов, публикация периодов, тесты и продление](offers.ru.md)
- [Настройка Platega и проверка платежа](payments.ru.md)
- [Управление клиентами, ограничениями, рефералами, сообщениями, напоминаниями, прокси и мониторингом](service-desk.ru.md)
- [Редактирование меню, инструкций, FAQ и шаблонов](texts.ru.md)

<a id="topic-5"></a>

## Оператор поддержки

- [Поиск, ответ, закрытие и повторное открытие обращения](operator.ru.md)
- [Действующие формы ввода](support-input.ru.md)
- [Поиск обращений и смена статуса](support-navigation.ru.md)
- [Проверка уведомлений другой стороны](support-notifications.ru.md)

<a id="topic-6"></a>

## Конечный пользователь

- [Начало работы, выбор тарифа, оплата, подключение и продление](customer.ru.md)
- [Отправка вопроса или вложения и поиск ответа](customer-support.ru.md)

<a id="topic-7"></a>

## Эксплуатация и обслуживание

- [Копирование, перенос, обновление, откат и вывод из эксплуатации](operations.ru.md)
- [Сохранение изменённых, пустых и удалённых текстов](stock-upgrade.ru.md)
- [Толкование административных отчётов](monitoring.ru.md)

<a id="topic-8"></a>

## Диагностика

- [Проверка запуска, Telegram, платежей и конвертации](troubleshooting.ru.md)
- [Сверка существующей транзакции провайдера](payment-recovery.ru.md)
- [Диагностика панели, ноды и подключения](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/troubleshooting.ru.md)

<a id="topic-9"></a>

## API и интеграции

- [Авторизация и проверка ответов APIV2](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.ru.md)
- [Поддерживаемые операции панели](panel-contract.ru.md)
- [Чтение клиентов и маркеров](native-panel-reads.ru.md)
- [Импорт коммерческих псевдонимов](commercial-marker-import.ru.md)
- [Управление внешними источниками подписок](external-sources.ru.md)
- [Выбор прокси Telegram](telegram-proxies.ru.md)
- [Приём платежей и фоновые проверки](payment-runtime.ru.md)
- [Обработка обратных вызовов](platega-callback-inbox.ru.md)
- [Независимая сверка статуса у провайдера](provider-reconciliation.ru.md)

<a id="topic-10"></a>

## Разработчик

- [Сборка, проверки и контроль поставки](development.ru.md)
- [Защита рабочих идентификаторов в репозитории](repository-data.ru.md)
- [Сборка автономного каталога экранов](screen-catalogue.ru.md)
- [Проверка текстов интерфейса](interface-copy.ru.md)
- [Подтверждения по F01–F32](acceptance.ru.md)
- [Изолированная проверка согласованной сборки](cloud-acceptance.ru.md)

<a id="topic-11"></a>

## История и технические материалы

### Навигация, тексты и доставка

- [Состояние навигации](navigation.ru.md)
- [Клавиатура ответов](menu-refresh.ru.md)
- [Видимость и проверка разрешений](feature-policy.ru.md)
- [Активный ввод](input-context.ru.md)
- [Выдача содержимого SQL](content-delivery.ru.md)
- [Подтверждённые правки текстов](sql-text-editing.ru.md)
- [Текст, форматирование и медиа](native-media.ru.md)
- [Подтверждения замены экрана](screen-publications.ru.md)
- [Состояние доставки Telegram](telegram-delivery.ru.md)
- [Информационные страницы](information.ru.md)
- [Дерево FAQ](faq.ru.md)
- [Просмотр FAQ](faq-browser.ru.md)
- [Управление FAQ](faq-management.ru.md)
- [Редактирование FAQ](faq-editing.ru.md)

### Пользователи и поддержка

- [Идентификация пользователя](customer-identity.ru.md)
- [Административный профиль](customer-profile.ru.md)
- [Каталог пользователей](user-directory.ru.md)
- [Ограничения](customer-restrictions.ru.md)
- [Рассылки](broadcasts.ru.md)
- [Личные сообщения](direct-messages.ru.md)
- [Напоминания об окончании](expiry-reminders.ru.md)
- [Шаблоны напоминаний](reminder-rendering.ru.md)
- [Жизненный цикл обращения](support.ru.md)
- [Списки и история](support-presentation.ru.md)
- [Подтверждения публикации](support-publication.ru.md)
- [Очистка исходного ввода](support-input-cleanup.ru.md)
- [Вложения](support-media.ru.md)
- [Медиагруппы](support-albums.ru.md)

### Каталог и решения по подпискам

- [Устройство каталога](catalog.ru.md)
- [Сведения о тарифе](catalog-editing.ru.md)
- [Редактор периодов](catalog-periods.ru.md)
- [Экран выбора группы](catalog-group-interface.ru.md)
- [Привязка группы](catalog-group-binding.ru.md)
- [Видимость и публикация](catalog-publication.ru.md)
- [Карточки подписок](subscription-reading.ru.md)
- [Ссылки доступа](subscription-links.ru.md)
- [Действующий платный доступ](existing-access.ru.md)
- [Выдача тестов](new-trials.ru.md)
- [Резервирование покупки](purchase-checkout.ru.md)
- [Расчёт смены тарифа](change-pricing.ru.md)
- [Расчёт и продление](settlement-and-renewal.ru.md)

### Заказы и подтверждения провайдера

- [Условия заказа](orders.ru.md)
- [Финансовая история](financial-order-reads.ru.md)
- [Выставление счёта](invoice-issuance.ru.md)
- [Закрытие до выставления счёта](local-order-closure.ru.md)
- [Подтверждения платежа](payment-evidence.ru.md)
- [Поздние платежи и закрытие](paid-order-lifecycle.ru.md)
- [Контракт создания счёта Platega](platega-creation-contract.ru.md)
- [Транспорт Platega](platega-create-transport.ru.md)
- [Проверка Platega](platega-verification.ru.md)

### Зафиксированные решения и прежние предложения

- [История ревизий и текущая схема](status.ru.md)
- [Аудит кандидата и границы проверки](final-audit.ru.md)
- [Исправления в PR 105](pr105-corrections.ru.md)
- [Журнал реализации](implementation-ledger.ru.md)
- [Прототип и тестовый запуск](interface-prototype.ru.md)
- [План каталога пользователей](user-directory-plan.ru.md)
- [План напоминаний](reminder-block-plan.ru.md)
- [Пересмотр совместимости API](panel-api-reassessment.ru.md)
- [Решение по отклонённой интеграции](panel-pr-disposition.ru.md)
- [Исторический адаптер команд](panel-commands.ru.md)
- [Отклонённое предложение для панели](history/panel-contract-rejected-proposal.ru.md)
- [Прежнее состояние реализации](history/status-before-release.ru.md)

<a id="topic-12"></a>

## Необязательный импорт истории

[Перенос истории прежнего бота](migration.ru.md) можно пропустить при чистой установке и обычном обновлении.
