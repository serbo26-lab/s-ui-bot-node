# Administrative group selection

Status: merged in PR #43; adapter code was deployed with welcome runtime
`77f693d`. The dedicated runtime has no panel connection configured, and no
installed group API acceptance is claimed. Applied migrations 1–21 are immutable.

## Connection ownership

Runtime settings may contain an optional `[panel]` table. Omitting it leaves
catalog metadata and periods usable and exposes an explanatory group screen.
Loading or initializing configuration does not read the integration credential
or perform network requests. Starting the dedicated prototype creates the
configured read client only after verifying the Telegram identity and webhook.
The asynchronous runtime closes that client on normal exit and polling failure.

```toml
[panel]
api_url = "https://panel.example.test/apiv2/bot/v1/"
expected_panel_id = "panel-example"
token_file = "/run/secrets/panel-integration-token"
timeout_seconds = 15
```

This must be the proposed scoped integration API and credential, not an ordinary
panel administrator token or the legacy client API. HTTPS verification, bounded
responses, identity checks and one-attempt behavior belong to the existing
`PanelClient`. No runtime fixture or legacy fallback substitutes for a missing
endpoint. Configuring an unimplemented endpoint produces an unavailable screen.

## Navigation and confirmation

The existing draft offer has a group entry. The directory uses the panel's
opaque cursor and a maximum of eight rows, respecting a smaller advertised page
size. It rejects overfilled pages, duplicate references, cursors exceeding
2,048 UTF-8 bytes and a cursor that does not advance. Native names are display data; callback payloads retain only
references, revisions and opaque positions. The original offer token is retained
independently from the directory's page-return chain.

A current mapping is read locally, but its displayed facts come from a fresh
panel read. Failure retains the mapping and reports that its current parameters
could not be confirmed. Unknown values never become zero or unlimited.

Selecting a row starts the existing confirmed binding use case. A separate
review shows the exact group name, actual assigned-location count and effective
group IP limit. The public offer title is unchanged. Free text cannot name or
replace a group. Confirmation rereads the facts and atomically saves the local
mapping and receipt. The offer remains a draft and no technical client is moved.

Cancel returns to the same group page. Page Back restores the predecessor;
successful Save returns directly to the real offer with its original catalog
parent. A saved receipt can resolve a repeated Save even after connection
configuration has been removed. Unsaved forms still require the read API.

## Verification

All 52 focused group dispatcher, directory and binding cases passed. The
configuration/runtime set passed 26 cases, including no credential/network I/O
during initialization and client closure on polling failure. Existing metadata
and period dispatcher cases passed after extracting the common review-input
lifecycle. Ruff and strict typing pass across 237 source files.

The focused checks use synthetic responses through the typed HTTP adapter and real SQLite.
They are not proof that the panel API has been implemented. Final head `6877154`
passed all 1,110 Linux CI tests at 94% coverage, both required checks, an OK
Sonar quality gate and zero unresolved findings. It merged at `2feefb8`.
Live API acceptance remains required. This work does not advance the verified percentage.

The dispatcher cases cover original-offer and page return, reconstructed previews,
confirmation-only writes, zero/local-only assignments, unknown facts, failed
reads, changed group facts, catalog conflicts, owner/role checks, configuration
removal, native SQL formatting and post-commit presentation failure. Existing SQL
copy is preserved by the normal seed process; revised default paragraphs apply
only where no prior value exists.
