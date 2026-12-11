# SQL content delivery

`telegram.content` is the shared boundary for welcome text, help and editable
documents. It accepts platform-neutral text/entity values from SQL; it does
not store another copy of text or reconstruct formatting from Markdown.

Plain documents use native Rich Message headings, paragraphs and actions.
Formatted documents use ordinary Telegram text with the original native
entities, preserving metadata such as target URLs, user mentions, code-block
language and custom-emoji IDs. This deliberately avoids translating the
editable entity model into a smaller rich-block formatting subset. A rejected
native Rich Message also falls back to the complete ordinary document.
Transport failures do not trigger a second send with an unknown first outcome.

One splitter bounds ordinary messages to 4,096 UTF-16 units. It keeps Unicode
surrogate pairs intact, moves a custom emoji wholly to the following chunk,
and clips other entity ranges into each message without dropping attributes.
The full text is retained. Return actions or a reply keyboard appear only on
the final chunk. The dispatcher must preserve per-view send ordering when
concurrent requests are introduced; this helper does not create background
tasks or a separate delivery queue.

An empty value is not replaced or reseeded by the delivery layer. For an empty
welcome, the menu controller separately uses the SQL menu prompt so navigation
remains available. Empty article publication and menu visibility belong to the
content use case. Content editors must validate their context's length,
placeholder and button-caption requirements before committing a revision.

The prototype now exercises this shared delivery path for welcome, FAQ,
support, simple notices and subscription URLs. Commercial offer cards remain
synthetic prototype views; production offer descriptions must use the same
formatted-content boundary when the catalog feature is implemented.
