# Platega verification boundary

[English](platega-verification.md) | [Русский](platega-verification.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

<!-- contents -->
**Contents**

1. [Contract and authority](#topic-1)
1. [Buyer commission compatibility](#topic-2)
1. [Transport and data handling](#topic-3)
1. [Evidence and limits](#topic-4)
<!-- /contents -->

See [settlement checks and interrupted renewals](settlement-and-renewal.md)
for conflicting totals, dispute holds, late payments and cycle recovery.

<a id="topic-1"></a>

## Contract and authority

This adapter reads one transaction through authenticated `GET /transaction/{id}`.
The provider documents `X-MerchantId` and `X-Secret` for API calls and callbacks.
Both callback headers must match; an authenticated callback is a reconciliation
signal, not a substitute for reading and verifying the recorded transaction.
See the [status API](https://docs.platega.com/проверка-статуса-оплаты-платежа-29203844e0)
and [callback contract](https://docs.platega.com/колбэки-общая-информация-2499110m0).

Expected transaction, merchant, payload and amount come from durable local order
and payment records, never the incoming callback. A new accepted receipt requires
the exact transaction, merchant, payload, `CONFIRMED`, `RUB` and purchased amount.
The documented merchant spelling `mechantId` and corrected `merchantId` are
accepted; conflicting aliases are rejected. Missing identity is not inferred
from successful authentication. Unknown statuses remain observations.

The status observation, verified money and successful entitlement application
are separate types and facts. Verification neither changes an order nor grants
access. [Invoice creation](platega-create-transport.md) follows its own durable
claim boundary. The [optional listener](payment-runtime.md) receives signals separately.

<a id="topic-2"></a>

## Buyer commission compatibility

The immutable order amount excludes the buyer's provider commission. There is
no percentage tolerance and no acceptance of arbitrary overpayment. The
established project rule allows only these additional confirmed RUB forms:

- Received amount minus a positive `comission` exactly equals the order amount,
  with integer `comissionType == 0`.
- For `SBPQR` only, received amount equals the whole-ruble ceiling of order plus
  commission; `paidAmount` equals the received amount, `pendingAmount` is zero,
  and commission contains no fractional kopecks.

All preceding identity checks still apply. The verified receipt keeps original
order amount, received amount, buyer fee and rounding separately. It never raises
the purchased price or grants extra time. Exact order amount is accepted without
subtracting merchant-side commission. Verified amounts must fit integer minor
units and the SQL money boundary.

The official schema names the commission fields but does not fully specify this
rounding behavior. The narrow rule is compatibility with the established project
policy, not a general claim about every provider payment method. Other fee forms
require explicit reconciliation rather than an invented tolerance.

<a id="topic-3"></a>

## Transport and data handling

Credentials are read from separate private files. HTTPS certificate verification
is enabled; environment proxies and redirect following are disabled. One bounded
GET has connection and total deadlines. The same bounded transport serves POST
without implicit retries. A
timeout, cancellation, HTTP error, malformed body or `UNKNOWN` never establishes
terminal non-payment or authorizes another invoice.

Panel and payment adapters share the bounded HTTP response reader, with separate
integration budgets and errors. The Platega budget is 64 KiB after HTTP decoding.
JSON decimals remain exact; duplicate members, malformed UUIDs, conflicting
merchant aliases, non-finite amounts and boolean monetary fields are rejected.
Errors and representations contain no credential, provider payload or identity.
Raw exceptions from transport and parsing are not chained into public failures.

The provider documents duplicate and unordered callbacks. [Durable reconciliation](provider-reconciliation.md) must therefore deduplicate by transaction identity and preserve
late confirmations, including a confirmation after a dispute, without applying
the same payment twice. Hold release, refund effects and unknown create outcomes
remain payment/application lifecycle work.

<a id="topic-4"></a>

## Evidence and limits

All 150 focused Platega and existing panel-adapter cases pass locally. Coverage
of the new provider boundary and shared response reader is 100% for statements
and branches in that run. Cases use invented data and mocked HTTPS transports;
no provider credentials, real payments, customer records or live provider calls
are used. Ruff and strict mypy pass across 322 source files. Own CI/Sonar must
pass before merge. Runtime `7d3bf17` passed all 1,611 Linux CI cases at 95%
coverage, both required checks and an OK Sonar quality gate with zero unresolved
issues. After rebasing onto PR #59, the checkout/provider/panel/order regression
set passed all 211 cases. Final PR #60 head `8eec164` passed all 1,639 Linux CI
cases at 94% coverage, both required checks and an OK Sonar quality gate with zero
unresolved issues. It merged at `c509dc2`. No Telegram exposure or test-host
deployment is claimed.
