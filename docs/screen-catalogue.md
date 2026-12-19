# Offline Telegram screen catalogue

[English](screen-catalogue.md) | [Русский](screen-catalogue.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

Download the `s-ui-bot-screens-<commit>` artifact from the CI run for the
reviewed commit. Extract it locally, verify `SHA256SUMS` and open `index.html`
in an ordinary browser. No server, Telegram account or operational settings
are required. The HTML has no remote dependencies. Its metadata file lists
the source revision, observed routes, state groups and walkthrough size.

A configured administrator can also use customer screens. The collector reads
the originating navigation role before dispatching an alert. For active support
messages and searches it uses the form or search source. Detached messages use
the synthetic recipient. A removed reply keyboard is shown as an empty menu.

## Reproduce from a clean full checkout

```sh
uv sync --frozen --extra dev
uv run --no-sync python scripts/catalog_export.py ../catalogue
cd ../catalogue
sha256sum index.html catalog.json > SHA256SUMS
sha256sum -c SHA256SUMS
```

Choose a new destination. The exporter checks out the pre-redesign resources,
sources and tests from Git object `19656a0a` into a temporary directory.
It runs a reference sample and the current cases in
`scripts/catalog_scenarios.txt`. A failing run cannot produce a release
catalogue. Keep the independent full test suite and the live acceptance
process in place. Times and synthetic identifiers can change between runs.

The capture plugin records application Screen objects, rich history entries
and selected messages, alerts and reply keyboards from the local Telegram
transport. For the support journey it matches actual inline keyboard sends
to the prepared views. This omits unshown navigation parents. An inline reply
changes only the controls of the current card. Photos and other attachments
use type indicators. Labels and UTF-16 formatting ranges are retained, links,
usernames and long identifiers are masked and callbacks and file contents are
omitted. All accounts, tickets, messages and transactions are test fixtures.

Use the role tabs, support walkthrough and before/after view to review
the interface. Ctrl+K focuses search. The arrow keys step between cases.
The state filter groups common cases heuristically. Each entry identifies
the original test and route. Duplicate samples collapse outside the walkthrough.
The catalogue represents rendered states, including error cases and intentionally
customized text. It cannot establish pixel-perfect wrapping, delivery or
accessibility on a particular version of Telegram.
