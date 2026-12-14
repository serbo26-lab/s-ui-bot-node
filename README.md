# S-UI Node Bot

Telegram sales and customer support for S-UI Node. The panel remains the
authority for VPN credentials, access and subscription content.

The legacy production service remains frozen. This project is being built and
tested separately before an explicitly approved migration.

## Project documentation

- [Architecture](docs/architecture.md)
- [Panel integration contract](docs/panel-contract.md)
- [Delivery and verification](docs/development.md)
- [Migration requirements](docs/migration.md)
- [Implementation status](docs/status.md)
- [Historical implementation ledger](docs/implementation-ledger.md)

See [repository rules](AGENTS.md) before making changes.

## Development

Install Python 3.14 and uv, then run:

```sh
uv sync --frozen --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest --cov --cov-report=xml
```

Runtime initialization is explicit: `sui-bot initialize --config /path/to/config.toml`.
Importing the package does not connect to Telegram or initialize a database.
