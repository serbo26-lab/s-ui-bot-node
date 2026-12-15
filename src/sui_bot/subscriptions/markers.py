"""Recognize paid access by desc convention, regardless of creation or payment origin."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

MARKER_KEYS = frozenset({"TGID", "PLAN", "PERIOD", "PERIOD_DAYS"})
POSITIVE_ID = re.compile(r"\d+\Z", re.ASCII)
KEY = re.compile(r"[A-Za-z0-9_-]+\Z")


@dataclass(frozen=True)
class PaidMarkers:
    telegram_id: int = field(repr=False)
    offer_key: str
    period_key: str | None
    period_days: int | None


def fields(desc: str) -> dict[str, str] | None:
    result: dict[str, str] = {}
    for token in desc.split():
        if token == "TEST":
            # Old trials are not paid accesses or imported new trial grants.
            return None
        key, separator, value = token.partition("=")
        if separator and key in MARKER_KEYS:
            if key in result or not value:
                return None
            result[key] = value
    return result


def bounded_number(value: str, *, positive: bool) -> int | None:
    if not POSITIVE_ID.fullmatch(value) or len(value) > 19:
        return None
    number = int(value)
    minimum = 1 if positive else 0
    return number if minimum <= number <= 2**63 - 1 else None


def paid_markers(desc: str, plans: Mapping[str, str]) -> PaidMarkers | None:
    """plans maps exact accepted PLAN values to configured commercial offer keys.

    Callers obtain that mapping from catalog/import configuration. It includes
    configured historical PLAN spellings, not hardcoded tariff/server names.
    Optional period markers remain optional for older clients. This function
    grants no payment/referral evidence, native write or active-access decision.
    """
    values = fields(desc)
    if values is None:
        return None
    owner = bounded_number(values.get("TGID", ""), positive=True)
    plan = values.get("PLAN", "")
    offer = plans.get(plan)
    if owner is None or not KEY.fullmatch(plan) or not offer:
        return None
    period = values.get("PERIOD")
    if period is not None and not KEY.fullmatch(period):
        return None
    raw_days = values.get("PERIOD_DAYS")
    days = bounded_number(raw_days, positive=False) if raw_days is not None else None
    if raw_days is not None and days is None:
        return None
    return PaidMarkers(owner, offer, period, days)
