# Tariff-change price calculation

[English](change-pricing.md) | [Русский](change-pricing.ru.md)

<!-- navigation -->
[Overview](../README.md) · [All guides](index.md)
<!-- /navigation -->

> Historical implementation record. Status and pending checks below refer to the indicated revision. For current controls see [running the catalog](offers.md) and [acceptance](acceptance.md).

This module computes the commercial supplement for an existing finite paid term.
It performs no catalog mutation, provider request or technical access operation.
Expired and perpetual subscriptions use their separately agreed full-period
purchase flow; zero/negative remaining time is rejected by this prorating path.

## Selection and rounding

The source and target select enabled pricing periods independently, each nearest
to the exact remaining time. An equal distance prefers the longer period; an
equal duration uses the stable period key for deterministic selection. Catalog
display order, period position and disabled prices cannot change that result.

Daily price comparison uses exact integer cross-products before decimal
conversion. The supplement is the daily-rate difference multiplied by the exact
remaining duration. Prices are integer RUB minor units; remaining time is integer
microseconds. No binary float, whole-day ceiling or premature integer-second
rounding is used. Calculations run in an explicit 96-digit Decimal context,
independent of a caller's global precision.

Round the resulting ruble amount to a whole ruble with `ROUND_HALF_UP`, then
convert to stored minor units. A strictly positive supplement is at least one
ruble. Equal rational daily prices yield an explicit zero charge. A lower daily
price is a `downgrade` with no charge value; it is not misrepresented as a free
change. The checkout layer must reject that prohibited active-term direction.

The returned pricing periods identify the calculation bases and target technical
terms. They do not mean another whole period was purchased or added to expiry.
The existing expiry, ownership, active traffic/reset behavior and group migration
remain responsibilities of the qualified order/entitlement use case. Referral
discount applies to the positive calculated charge afterward; this module does
not invent discount eligibility.

## Verification

The 19 focused pricing cases cover independent nearest selection, tie ordering,
disabled periods, sub-second time, RUB half-up boundaries, a tiny positive
supplement, equal-rate free change, rejected downgrade, caller Decimal precision,
expired access, invalid terms and money overflow. Together with immutable-order
tests, the local set passed all 52 cases.

A private comparison ran the legacy pure pricing functions against the new
calculation for 1,200 invented whole-second/whole-ruble combinations. Direction,
both selected period keys and allowed charge amounts matched. Legacy source was
not copied into the repository and no network/production call was involved.

PR #58 final head `23ea7cf` passed all 1,498 Linux CI cases at 94% coverage,
both required checks and an OK Sonar quality gate with zero unresolved issues.
It merged at `2d7826b`. Integration with current catalog/ownership admission
remains required. No production tariff change, invoice or entitlement is enabled.
