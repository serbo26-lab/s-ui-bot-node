# S-UI Nodes · Telegram guides

[English](index.md) | [Русский](index.ru.md)

<!-- navigation -->
[Overview](../README.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Getting started](#topic-1)
1. [Installation](#topic-2)
1. [System administrator](#topic-3)
1. [Service administrator](#topic-4)
1. [Support operator](#topic-5)
1. [End user](#topic-6)
1. [Operations and maintenance](#topic-7)
1. [Diagnostics](#topic-8)
1. [API and integrations](#topic-9)
1. [Development](#topic-10)
1. [History and technical material](#topic-11)
1. [Optional legacy data import](#topic-12)
<!-- /contents -->

Start with the guide for your role. Telegram button names follow the shipped Russian interface. Technical records describe specific implementation and verification points. For a new installation use the current installation guides.

<a id="topic-1"></a>

## Getting started

- [See where technical and commercial data live](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/architecture.md)
- [Understand the bot modules and boundaries](architecture.md)
- [Recognize panel screens](https://github.com/serbo26-lab/s-ui-frontend-node/blob/main/docs/interface.md)

<a id="topic-2"></a>

## Installation

- [Prepare the panel, agent, group and API access](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/install.md)
- [Create a bot, install the wheel and choose the launch mode](install.md)

<a id="topic-3"></a>

## System administrator

- [Run a single service and protect its credentials](service.md)
- [Handle data safely](data-handling.md)
- [Manage the technical client account](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/administration.md)

<a id="topic-4"></a>

## Service administrator

- [Create plans, publish periods and handle trials and renewals](offers.md)
- [Configure Platega and investigate a payment](payments.md)
- [Manage customers, restrictions, referrals, messages, reminders, proxies and monitoring](service-desk.md)
- [Edit the menu, instructions, FAQ and templates](texts.md)

<a id="topic-5"></a>

## Support operator

- [Find, answer, close or reopen a conversation](operator.md)
- [Understand active input forms](support-input.md)
- [Find tickets and change status](support-navigation.md)
- [Check delivery to the other party](support-notifications.md)

<a id="topic-6"></a>

## End user

- [Start, choose a plan, pay, connect and renew](customer.md)
- [Send a question or attachment and find the answer](customer-support.md)

<a id="topic-7"></a>

## Operations and maintenance

- [Back up, transfer, update, roll back and retire](operations.md)
- [Preserve edited, empty and deleted texts](stock-upgrade.md)
- [Interpret administrative reports](monitoring.md)

<a id="topic-8"></a>

## Diagnostics

- [Check startup, Telegram, payments and conversion](troubleshooting.md)
- [Investigate an existing provider transaction](payment-recovery.md)
- [Diagnose the panel, node or connection](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/troubleshooting.md)

<a id="topic-9"></a>

## API and integrations

- [Authenticate and check APIV2 responses](https://github.com/serbo26-lab/s-ui-node/blob/main/docs/api.md)
- [Review supported panel operations](panel-contract.md)
- [Interpret client records and markers](native-panel-reads.md)
- [Import commercial aliases](commercial-marker-import.md)
- [Manage external subscription sources](external-sources.md)
- [Review Telegram proxy selection](telegram-proxies.md)
- [Configure payment intake and background checks](payment-runtime.md)
- [Inspect callback handling](platega-callback-inbox.md)
- [Compare provider status independently](provider-reconciliation.md)

<a id="topic-10"></a>

## Development

- [Build, test and review delivery](development.md)
- [Keep operational identifiers out of source control](repository-data.md)
- [Build the offline screen catalogue](screen-catalogue.md)
- [Review interface text](interface-copy.md)
- [Track evidence for F01–F32](acceptance.md)
- [Check the integrated candidate in isolation](cloud-acceptance.md)

<a id="topic-11"></a>

## History and technical material

### Navigation, copy and delivery

- [Navigation state](navigation.md)
- [Reply keyboard](menu-refresh.md)
- [Visibility and permission checks](feature-policy.md)
- [Active input](input-context.md)
- [SQL content delivery](content-delivery.md)
- [Confirmed text edits](sql-text-editing.md)
- [Text, entities and media](native-media.md)
- [Screen replacement receipts](screen-publications.md)
- [Telegram delivery state](telegram-delivery.md)
- [Information pages](information.md)
- [FAQ tree](faq.md)
- [FAQ reader](faq-browser.md)
- [FAQ administration](faq-management.md)
- [FAQ editing](faq-editing.md)

### Customers and support

- [Customer identity](customer-identity.md)
- [Administrative profile](customer-profile.md)
- [User directory](user-directory.md)
- [Restrictions](customer-restrictions.md)
- [Broadcasts](broadcasts.md)
- [Direct messages](direct-messages.md)
- [Expiry reminders](expiry-reminders.md)
- [Reminder templates](reminder-rendering.md)
- [Ticket lifecycle](support.md)
- [Lists and history](support-presentation.md)
- [Publication receipts](support-publication.md)
- [Input cleanup](support-input-cleanup.md)
- [Attachments](support-media.md)
- [Media groups](support-albums.md)

### Catalog and subscription decisions

- [Catalog model](catalog.md)
- [Plan metadata](catalog-editing.md)
- [Period editor](catalog-periods.md)
- [Group selection screen](catalog-group-interface.md)
- [Group binding](catalog-group-binding.md)
- [Visibility and publication](catalog-publication.md)
- [Subscription cards](subscription-reading.md)
- [Access links](subscription-links.md)
- [Existing paid access](existing-access.md)
- [Trial grants](new-trials.md)
- [Purchase reservation](purchase-checkout.md)
- [Change calculation](change-pricing.md)
- [Settlement and renewal](settlement-and-renewal.md)

### Orders and provider evidence

- [Order terms](orders.md)
- [Financial history](financial-order-reads.md)
- [Invoice issuance](invoice-issuance.md)
- [Closure before invoicing](local-order-closure.md)
- [Payment evidence](payment-evidence.md)
- [Late payments and closure](paid-order-lifecycle.md)
- [Platega request contract](platega-creation-contract.md)
- [Platega transport](platega-create-transport.md)
- [Platega verification](platega-verification.md)

### Recorded decisions and earlier proposals

- [Revision history and current schema](status.md)
- [Candidate audit and verification limits](final-audit.md)
- [Corrections in PR 105](pr105-corrections.md)
- [Implementation ledger](implementation-ledger.md)
- [Prototype and test runtime](interface-prototype.md)
- [Directory plan](user-directory-plan.md)
- [Reminder plan](reminder-block-plan.md)
- [API compatibility review](panel-api-reassessment.md)
- [Rejected integration decision](panel-pr-disposition.md)
- [Historical command adapter](panel-commands.md)
- [Rejected panel proposal](history/panel-contract-rejected-proposal.md)
- [Earlier implementation status](history/status-before-release.md)

<a id="topic-12"></a>

## Optional legacy data import

Skip [importing historical bot records](migration.md) for fresh installations and routine upgrades.
