# Administrative catalog metadata editing

[English](catalog-editing.md) | [Русский](catalog-editing.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Scope and input transaction](#topic-1)
1. [Save and recovery](#topic-2)
1. [Presentation and boundaries](#topic-3)
1. [Local verification](#topic-4)
1. [Dedicated Telegram acceptance](#topic-5)
<!-- /contents -->

> Historical implementation record. Status and pending checks below refer to the indicated revision. For current controls see [running the catalog](offers.md) and [acceptance](acceptance.md).

Status: implemented in PR #38 and accepted on the dedicated test bot.
Runtime revision `946f139` includes migrations 17–18, upgraded from schema 16
after a verified online backup. Applied migrations 1–18 are now immutable.

<a id="topic-1"></a>

## Scope and input transaction

The administrative Sales entry opens the draft catalog. Creation, title editing
and formatted-description editing use one shared input coordinator. The current
feature does not publish an offer, select a group, edit periods, create an order
or change technical access. Those remain required catalog scenarios.

`catalog.draft_store` owns transaction-local draft commands. `CatalogDrafts`
delegates to those same commands inside its normal repository transaction.
Metadata input calls the commands with the coordinator's connection instead.
There is no nested write transaction and no duplicate catalog SQL in handlers.

`catalog_edit_forms` stores actor, source context, selected field, expected offer
revision, staged rich value and form revision. Text is not placed in navigation
state. The form lasts at most one hour and never outlives its originating view.
Beginning a form rechecks the actual actor/chat/message binding and stored role
inside the input transaction. A stale source cannot cancel an unrelated input.

Capture changes the form to preview and stops free-text intake. It does not
create or modify an offer. Invalid content advances the source-update barrier
while retaining the prompt. Explicit Edit resumes intake; explicit empty
description is a valid preview. Cancel and menu exit leave catalog data intact.

<a id="topic-2"></a>

## Save and recovery

Save validates the form revision and the offer's expected revision. Catalog
mutation, saved-form receipt, input completion and update ordering commit
together. A new offer key derives from the persisted form identifier and is
stable across retries. A failure after the catalog write rolls everything back.
Concurrent edits conflict and retain the staged value rather than overwrite
another administrator's change.

A saved form records its result key and the preview revision that was accepted.
Replay returns that committed result without creating another offer or ending
a newer input context. `InputCoordinator.record_update` can advance the actor's
update barrier without changing that context, so a late answer from before the
replayed action cannot attach to it. Stale/duplicate barriers do not invalidate
the already-committed receipt.

The result key is a logical receipt reference, not a catalog usage foreign key.
It must not prevent a future correctly guarded deletion of an unused offer. A
saved receipt never recreates a later-removed result. A presentation failure
after commit does not undo the saved draft; the catalog remains its recovery
entry point. Shared screen receipts govern message acknowledgement and reuse.

<a id="topic-3"></a>

## Presentation and boundaries

Catalog lists use a bounded keyset projection ordered by position/key. Counts
and rows share a local read transaction. List reads omit descriptions and full
period collections. Cards read metadata and actual period counts. Names remain
literal text; descriptions preserve native entities through the shared codec,
template renderer and UTF-16 splitter.

Long descriptions and previews have complete formatted pages. Navigation stores
only stable identifiers, revisions and cursor/page state. Saving metadata returns
to the current offer and retains the actual source list page. Cancel restores
the source without applying staged content. Closing a card changes only its
input/UI state. Current administrator permission and the stored administrative
view role are required for every action.

No panel API, node, credential, payment-provider or external-source operation is
part of this feature. User-facing copy identifies draft status and the currently
unimplemented period/group/publication functions. Customer sales acceptance,
full catalog controls and a verified panel contract remain outstanding.

<a id="topic-4"></a>

## Local verification

The composed catalog/profile compatibility set passed 22 cases. The expanded
catalog browser, query, form, transaction, identity and WAL set passed 59 cases.
It covers actual dispatcher routing, staged creation, native description
entities, restart, exact list-page return, explicit empty values, menu exit,
concurrent revision conflict, role loss and a presentation failure after commit.
The latter keeps one saved draft and recovers through the catalog; stale Save
controls do not duplicate it. Ruff and strict typing pass across 211 source
files. Runtime revision `946f139` passed all 960 CI tests at 94% coverage and
SonarCloud with an OK quality gate and zero unresolved findings before deployment.

<a id="topic-5"></a>

## Dedicated Telegram acceptance

The real administrator interface exercised Sales → catalog → new tariff →
preview → Create draft. The prompt and shared input context survived a real
service restart before text capture. No offer existed before confirmation;
confirmation produced one hidden draft with a stable key and completed input.

A title preview expired during an interruption longer than its one-hour limit.
Its Save action was rejected and the stored draft was unchanged. Reopening the
same saved draft through a fresh administrator menu allowed a new title edit.
Its confirmed save retained the stable key and incremented the offer revision.

Description input through Telegram Desktop preserved a native bold entity in
preview while the stored description remained empty. Confirming saved the text
and entity once. A second controlled restart retained the edited draft. Back
then restored the original catalog page and cursor, with a completed screen
presentation receipt. Existing catalog rows, periods, support messages, FAQ and
customer identity were unchanged. The sole synthetic hidden draft remains on
the dedicated test bot for subsequent period-editor checks.

Both controlled restarts completed with zero automatic restarts. Deployment
left the test panel process and binary unchanged. No production operation was
performed. Mobile, independent-account and larger-text acceptance remain open;
this short live description does not substitute for those checks. Long text,
concurrency, post-commit failure and role-loss evidence comes from local tests.
Final documentation checks must pass separately before PR merge.

Period integration subsequently reuses the same `TextFormInput`, bound source
validation and contextual exit helpers as metadata editing. Surviving non-Save
buttons on an already-saved metadata form now resolve through the saved receipt
and update barrier as well. A dispatcher regression confirms that this recovery
preserves a newer input and rejects an earlier answer. Installation continues
to preserve all stored SQL copy rather than overwrite prototype defaults.
