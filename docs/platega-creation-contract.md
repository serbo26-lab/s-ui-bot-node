# Platega invoice creation contract

## Request values

`CreateRequest` freezes the provider account, stable numeric Telegram identity,
integer purchased amount, order payload, rendered description and return URLs.
It is a wire contract, not checkout admission or permission to create a payment.
The future issuance service must obtain these values from the held immutable
order and the existing customer registry, never a callback-supplied identity.
The description must come from the SQL copy renderer; the adapter has no default
customer-facing text.

The [official method-free endpoint](https://docs.platega.com/создание-платежной-ссылки-без-заданного-метода-46297329e0)
lets the payer select a method on the provider form. The body omits both
`paymentMethod` and caller-generated `id`. It supplies stable `metadata.userId`
and the documented numeric Telegram identity at `telegram.org` in `user_email`.
No mutable username, invented per-order email or server IP is sent as customer
identity. Fixtures use invented numeric identities only; the exact public
Telegram domain is included in the repository reference allowlist.

The JSON amount is a number with two decimal places, generated directly from
validated integer minor units. It is never a binary float or a quoted monetary
value. Arbitrary descriptions, payloads and URLs pass through the JSON encoder.
Serialization is deterministic so durable issuance can fingerprint the exact
request. Provider values revalidate model instances without serializing an
unchecked copy first; invalid values cannot escape through serializer warnings.

## Response values

`CreatedInvoice` records the generated transaction UUID, protected checkout URL,
provider status and documented duration. The provider prose names `redirect`
while its example uses `url`; either is accepted, but conflicting aliases fail.
The response uses the same bounded, lossless, duplicate-rejecting JSON decoder
as transaction status. Missing or malformed success data is an unknown create
outcome, never a reason to create a replacement automatically.

The checkout address is taken from each response, without a hardcoded payment
form domain. Shared HTTPS authority validation serves the panel root, provider
root and invoice URLs; their path/query constraints remain separate. Checkout
and return URLs must fit the native button budget after URL normalization,
including Unicode percent encoding. Embedded credentials, fragments, controls,
malformed authorities and port zero are rejected.

Checkout URLs remain secret values in representations. Future durable storage
must persist the actual protected URL explicitly, not a redacted diagnostic
serialization. A create response, including one saying `CONFIRMED`, is not a
verified payment. Independent authenticated transaction verification is required.

## Delivery state

All 255 local creation, status-verification, transport, panel-adapter and native
payment-evidence cases passed. Tests first reproduced oversized normalized URLs
and warnings from unchecked model serialization; both now reject safely. Ruff,
strict mypy across 329 source files and repository-data checks pass.
The subsequent ASCII-duration refinement passed all 70 creation-contract cases,
including rejection of Unicode decimal digits in provider durations.

This module sends no POST, creates no intent or invoice, adds no migration and
has no Telegram entry. Durable prepared/requested/unknown/issued state, one-send
claiming, atomic result/reference storage and crash recovery must precede any
live provider create call. Own exact-head CI and Sonar remain required.

Final PR #62 head `4a8b86d` passed all 1,746 Linux CI cases at 95% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `b671d07`. No deployment or completed checkout is claimed.
