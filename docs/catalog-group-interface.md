# Administrative native group selection

[English](catalog-group-interface.md) | [Русский](catalog-group-interface.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

The active candidate uses the existing native API. Earlier opaque-profile and
capability-based implementation notes are historical evidence in the ledger,
not the current runtime contract. No panel deployment accompanies this change.

## Connection ownership

The `[panel]` table is optional for the prototype. The service requires it.
Without a panel in the prototype, metadata and periods remain usable and
the group screen explains the missing connection. Loading the configuration
does not contact the panel. The test runtime constructs the native client after
checking the Telegram identity and webhook. It closes the client on normal
and failed polling. See [installation](install.md) for mode-specific checks.

```toml
[panel]
key = "primary"
api_url = "https://panel.example.test/example/apiv2/"
token_file = "/run/secrets/panel-native-token"
timeout_seconds = 15
```

`key` is a local configuration name, not a server identity or credential scope.
The native token uses the existing panel authorization model. The rejected
`/bot/v1/` root and `expected_panel_id` are not accepted runtime settings. HTTPS
verification, response/time bounds, redacted errors and resource ownership are
shared with the native adapter. There is no SSH or direct panel database access.

## Navigation and confirmation

The directory reads `GET antiabuse/groups` and creates local pages of eight exact
names in deterministic order. A cursor combines the complete list fingerprint
and offset; a changed list requires Refresh instead of silently shifting rows.
Telegram callback data carries only a navigation token and action. Exact Unicode,
spaces and long native names stay in bot-owned state, independently of callback
byte limits. No opaque panel profile IDs or remote pagination are invented.

Current displayed facts come from fresh native group, node and IP-settings
reads. Configured zero nodes is valid; malformed or missing facts are an error.
Failure retains the selection and reports that current facts are unavailable.
Selecting a row starts the shared confirmation form. Free text cannot replace a
group. Save rereads the complete facts and commits mapping, offer revision,
saved receipt and input completion in one short bot SQL transaction. No panel
record, assignment or enforcement setting changes.

Cancel returns to the same page. Page Back restores its predecessor. Save returns
to the original offer. A saved receipt resolves repeated confirmation without
requiring the panel; unsaved forms still require the current read. Owner, role,
source, expiry and concurrent-edit checks remain shared with other catalog forms.

Live API and Telegram acceptance on the designated test host remain required.
Local protocol/dispatcher evidence does not authorize production deployment.
