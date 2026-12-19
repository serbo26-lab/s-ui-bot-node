# SQL content delivery

[English](content-delivery.md) | [Русский](content-delivery.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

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

At the prototype revision below this path served the welcome, FAQ, support, simple notices and subscription URLs. Offer cards were synthetic and the planned catalog required formatted descriptions. The integrated [catalog](catalog.md) now stores each description with its entities.

## Live acceptance

Revision `e139bf2d51ec892be13597b3efc20c87a6e84fdd` was built from a clean
checkout and deployed only to the designated test host. The dedicated bot
accepted a formatted FAQ read through the real repository and presenter:
bold text, a link target, code-block language and contextual return all
survived. Telegram Desktop 7.5.2 displayed those elements. The probe restored
the original SQL text with an expected-revision update and ran as the dedicated
unprivileged service account. No token was printed. The bot service remained
active with zero restarts and no error-priority journal entries; the test
panel PID and binary were unchanged by deployment.
