# S-UI Node Bot

Telegram sales and customer support for S-UI Node. The panel remains the
authority for VPN credentials, access and subscription content.

The new bot is developed independently of the legacy service. Migration and
activation require a separate release decision.

## Interface and upgrades

Review the [offline screen catalogue](docs/screen-catalogue.md),
[interface copy](docs/interface-copy.md), [support flow](docs/support-input.md)
and [settlement safeguards](docs/settlement-and-renewal.md). Follow the
[SQL copy upgrade](docs/stock-upgrade.md) for schema 66 before starting workers.

## Review candidate

Start with the [candidate audit](docs/final-audit.md), [review sequence](docs/status.md)
and [F01–F32 register](docs/acceptance.md). The service includes real sales,
support, native reads, payment reconciliation and access application. Only use
isolated infrastructure for testing. The dedicated test entry point can also
send requests and change technical access.

Automatic trial cleanup and external source reconciliation require the
[conditional panel API](docs/panel-contract.md) and explicit opt-in. The
default profile omits these workers. Legacy cutover requires separate
reconciliation and approval. Follow the [operating guide](docs/service.md)
for private configuration, owned polling and rollback.

## Project documentation

- [Architecture](docs/architecture.md)
- [Panel integration contract](docs/panel-contract.md)
- [Delivery and verification](docs/development.md)
- [Migration requirements](docs/migration.md)
- [Implementation status](docs/status.md)
- [Historical implementation ledger](docs/implementation-ledger.md)

See [repository rules](AGENTS.md) before making changes.

## Development

Use Python 3.14 and uv. The complete CI commands follow. For local changes
run the affected slices as described in AGENTS.md.

```sh
uv sync --frozen --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov --cov-report=xml
```

See [local integration](docs/cloud-acceptance.md) for the opt-in panel suite.
Use `sui-bot initialize --config FILE` for offline initialization.
Importing the package does not connect to Telegram or initialize a database.
