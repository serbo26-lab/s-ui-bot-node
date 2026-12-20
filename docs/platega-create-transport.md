# Platega create transport

[English](platega-create-transport.md) | [Русский](platega-create-transport.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Invocation and wire behavior](#topic-1)
1. [Advisory expiry and identity](#topic-2)
1. [Evidence and limits](#topic-3)
<!-- /contents -->

<a id="topic-1"></a>

## Invocation and wire behavior

`PlategaClient.create` implements the controlled creator port used by
`InvoiceIssuer`. Application handlers must use that issuer after qualified
checkout; they must not call the transport directly. This change adds no
Telegram route or automatic runtime activation.

The adapter checks that the frozen request belongs to its configured merchant
and that supplied immutable bytes exactly match the validated request. It sends
one authenticated `POST /v2/transaction/process` with JSON content, no supplied
transaction ID and no preselected method. There is no undocumented idempotency
header, redirect following or transport retry. Both reads and creates reuse the
bounded HTTPS transport with explicit connection and total deadlines.

A successful HTTP status must still contain the required transaction identity,
protected HTTPS checkout URL and provider status. The adapter checks available
response merchant claims against the configured account. Invalid JSON, ambiguous
identities/URLs, an oversized response or an HTTP/transport failure cannot become
an empty success or authorize another create request. Cancellation propagates.
A create response never substitutes for independent financial verification.

<a id="topic-2"></a>

## Advisory expiry and identity

The provider schema does not define a duration format. Missing or unfamiliar
expiry is represented as unavailable while retaining a valid transaction and
checkout URL. Recognized ASCII time spans include .NET day/fraction forms;
fractional seconds do not change monetary values. Local expiry metadata is never
proof of terminal non-payment, cancellation or permission to replace an invoice.

Provider UUIDs normalize to one representation before comparison and SQL writes.
This includes merchant aliases and callback account identity. The callback secret
remains an exact constant-time comparison. Different accounts, payloads,
currencies and purchased amounts still cannot pass payment verification.

Migration 29 makes stored expiry nullable without rewriting migrations 1–28.
It copies every request byte, hash, phase, timestamp and private result before
replacing the table and restoring its guards. The composite order/transaction
relationship is retained. The whole migration is transactional: interruption
after dropping the original table restores it, its guards and original money.

<a id="topic-3"></a>

## Evidence and limits

> Historical results through PR #64. The percentage below used the retired measure. Use the [function register](acceptance.md) for current status.

All 421 composed local contract, verification, HTTP, native issuance, financial
evidence, order, checkout, customer, startup and migration cases passed. Coverage
of the provider adapter and issuance packages was 99.35%; the provider package
had 100% statement/branch coverage in that run. The independent 80-case transport,
customer/startup and upgrade set passed earlier.

Tests compose the actual HTTP adapter with native SQLite and mocked HTTPS. They
verify the claim is committed before the POST, request bytes remain unchanged,
restart returns the recorded result, uncertainty sends no second request, and
unavailable expiry persists. Direct schema-28 upgrade retains prepared,
requested, unknown, issued and paid records. Interrupted migration rolls back
all data and guards before a successful retry.

All identities, accounts, credentials and HTTP responses are invented. No real
provider request or deployment occurred. Migrations 26–29 remain undeployed;
applied migrations 1–25 are immutable. Final PR #64 head `5d54eb8` passed all
1,856 Linux CI cases at 95% coverage, both required checks and an OK Sonar quality
gate with zero unresolved issues. It merged at `8681eaf`.
The separate [recovery boundary](payment-recovery.md), provider reconciliation,
checkout UI and complete commercial acceptance remain required. Overall verified
goal progress remains 64%.
