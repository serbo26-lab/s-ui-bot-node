# S-UI Node Bot

[English](README.md) | [Русский](README.ru.md)

<!-- navigation -->
[All guides](docs/index.md)
<!-- /navigation -->

Telegram storefront, subscription management and customer support for **S-UI Nodes**. The bot keeps orders, payments, notices and conversations in its own SQLite database. The [panel](https://github.com/serbo26-lab/s-ui-node/blob/main/README.md) issues credentials, assigns nodes, enforces limits and renders subscriptions. Its [web interface](https://github.com/serbo26-lab/s-ui-frontend-node/blob/main/README.md) is embedded in the panel.

[Install the product](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.md) · [Configure the bot](docs/install.md) · [Use a subscription](docs/customer.md) · [Resolve a problem](docs/troubleshooting.md)

## Quick start

The integrated reference is bot 0.1.0, schema 68, S-UI Nodes 1.6.11 with its pinned frontend and sing-box 1.14.9. No standalone GitHub release is published here. The bot is developed independently of the legacy service. Actual historical migration and activation need separate reconciliation and approval. The included Telegram interface is Russian.

1. For a build check in a clean checkout use Python 3.14 and uv with the committed lock. The service guide uses Debian 13 amd64, systemd, one polling owner, a private database and HTTPS to Telegram, the panel and Platega.

```sh
uv sync --frozen --no-dev --python 3.14
uv run --frozen --no-dev sui-bot --help
```

2. Follow [installation and TOML](docs/install.md). Use `sui-bot initialize --config FILE` on a new private database for offline initialization. It writes local state. Importing the package alone neither initializes a database nor connects to Telegram.
3. Check [service operation](docs/service.md), then the [first offer](docs/offers.md), [payment handling](docs/payments.md) and [subscription card](docs/customer.md). Test only in isolation. **Both polling modes can send real messages and change access.** Automatic trial cleanup and external link reconciliation require explicit opt-in and a compatible [conditional API](docs/panel-contract.md).

## Interface and upgrades

- [Service administration](docs/service-desk.md) · [Text editor and FAQ](docs/texts.md) · [Operator guide](docs/operator.md) · [Customer support](docs/customer-support.md)
- [Offline screen catalogue](docs/screen-catalogue.md) · [Interface copy](docs/interface-copy.md) · [Support input](docs/support-input.md)
- [Backup, upgrade and rollback](docs/operations.md) · [Preserve SQL edits](docs/stock-upgrade.md) · [Settlement checks](docs/settlement-and-renewal.md) · [Migration](docs/migration.md)

## Review candidate

The [acceptance register](docs/acceptance.md) distinguishes connected workflows from verified scenarios. Check [remaining limits](docs/final-audit.md) and [implementation status](docs/status.md) before considering live use.

## Project documentation

[Architecture](docs/architecture.md) · [Panel contract](docs/panel-contract.md) · [Delivery and verification](docs/development.md) · [Historical implementation ledger](docs/implementation-ledger.md)

## Development

Read the [repository rules](AGENTS.md). Local changes use affected checks. The full quality commands and [optional isolated panel suite](docs/cloud-acceptance.md) serve different purposes.

```sh
uv sync --frozen --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov --cov-report=xml
```

## Authors and license

Developed by the contributors to [serbo26-lab/s-ui-bot-node](https://github.com/serbo26-lab/s-ui-bot-node). Distributed under [GNU GPL v3 only](LICENSE).
