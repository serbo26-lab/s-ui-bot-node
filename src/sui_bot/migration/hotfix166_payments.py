"""Map historical payments only from actual HOTFIX166 observations."""

import hashlib
import json
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sui_bot.migration.exchange import HistoricalOrder, HistoricalPaymentEvent
from sui_bot.orders.models import Charge, OrderKind

KINDS = {"buy": OrderKind.PURCHASE, "renew": OrderKind.RENEW, "tariff_change": OrderKind.CHANGE}


def moment(value: float | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value is not None else None


def observed(value: float) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def proof(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def rubles(value: object) -> int:
    amount = Decimal(str(value)) * 100
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        raise ValueError("Invalid source RUB amount")
    return int(amount)


def records(
    db: sqlite3.Connection, reviewed: tuple[HistoricalOrder, ...], aliases: dict[str, str]
) -> tuple[HistoricalOrder, ...]:
    overrides = {order.id: order for order in reviewed}
    if len(overrides) != len(reviewed):
        raise ValueError("Duplicate reviewed payment")
    found = []
    timeline: dict[int, list[HistoricalPaymentEvent]] = {}
    for event in db.execute("SELECT * FROM payment_events ORDER BY created_at,id"):
        timeline.setdefault(event["payment_id"], []).append(
            HistoricalPaymentEvent(
                id=event["id"],
                kind=event["event_type"],
                at=observed(event["created_at"]),
                actor=event["actor_id"],
                role=event["actor_type"],
                payment_method=event["payment_method"],
                details=json.loads(event["details_json"] or "{}"),
            )
        )
    events: dict[int, list[dict[str, Any]]] = {}
    for event in db.execute(
        "SELECT payment_id,details_json,created_at FROM payment_events "
        "WHERE event_type='provider_payment_verified' AND payment_method='platega' "
        "ORDER BY created_at,id"
    ):
        events.setdefault(event["payment_id"], []).append(dict(event))
    for source_row in db.execute("SELECT * FROM payments ORDER BY id"):
        row = dict(source_row)
        value = source_order(
            row, events.get(row["id"], []), tuple(timeline.pop(row["id"], ())), aliases
        )
        review = overrides.pop(value.id, None)
        found.append(check_reviewed(review, value) if review else value)
    if overrides:
        raise ValueError("Reviewed payment missing from the source")
    if timeline:
        raise ValueError("Payment events are missing their order")
    return tuple(found)


def source_order(
    row: Mapping[str, Any],
    evidence: list[dict[str, Any]],
    timeline: tuple[HistoricalPaymentEvent, ...],
    aliases: dict[str, str],
) -> HistoricalOrder:
    if evidence and (row["provider"] != "platega" or not row["provider_charge_id"]):
        raise ValueError("Payment proof is missing its provider transaction")
    value = normalize(row, evidence[0] if evidence else None, aliases)
    for event in evidence[1:]:
        repeated = normalize(row, event, aliases)
        if repeated.received_minor != value.received_minor:
            raise ValueError("Conflicting provider amounts")
    # Keep every event. Unsupported adjustment evidence requires reconciliation.
    adjustment = any(
        flag in event.kind.lower()
        for event in timeline
        for flag in ("refund", "chargeback", "dispute")
    )
    unresolved = (
        value.unresolved
        or adjustment
        or row["provider_status"] in {"CHARGEBACKED", "PARTIALLY_REFUNDED", "REFUNDED", "DISPUTED"}
    )
    return HistoricalOrder.model_validate(
        value.model_dump() | {"events": timeline, "unresolved": unresolved}
    )


def check_reviewed(order: HistoricalOrder, fresh: HistoricalOrder) -> HistoricalOrder:
    if order.charge != fresh.charge or order.stars != fresh.stars:
        raise ValueError("Reviewed amounts differ from the source")
    if order.provider != fresh.provider and not (
        order.provider == "test_stars" and fresh.provider == "stars"
    ):
        raise ValueError("Reviewed provider differs from the source")
    # The mapping can add purchased terms or exclude a historical Stars test.
    # It cannot replace fresh service evidence, dated receipts or payment events.
    expected = fresh.model_copy(update={"terms": order.terms, "provider": order.provider})
    if order != expected:
        raise ValueError("Reviewed payment differs from current source evidence")
    return expected


def normalize(
    row: Mapping[str, Any], event: Mapping[str, Any] | None, aliases: dict[str, str]
) -> HistoricalOrder:
    key = str(row["id"])
    transaction = row["provider_charge_id"] or None
    status = row["status"]
    original_plan = row["tarif_key"]
    data: dict[str, object] = {
        "id": key,
        "owner": row["user_id"],
        "kind": KINDS[row["kind"]],
        "offer": aliases.get(original_plan, original_plan),
        "period": row["period_key"] or "legacy",
        "terms": None,
        "charge": None,
        "created": observed(row["created_at"]),
        "status": status,
        "provider": row["provider"],
        "transaction": transaction,
        "unresolved": status in {"pending", "processing"}
        or row["application_status"]
        in {
            "recovery_required",
            "verification_conflict",
            "apply_failed",
        },
    }
    data.update(funds(row, event))
    if row["application_status"] == "applied" and row["applied_at"] is not None:
        data["applied_at"] = moment(row["applied_at"])
        data.setdefault("proof_sha256", proof(json.dumps(dict(row), sort_keys=True)))
    if row["provider"] == "platega" and not data.get("verified_at"):
        canceled = row["provider_status"] == "CANCELED" and status == "failed"
        data["status"] = "CANCELED" if canceled else status
        data["unresolved"] = (
            not canceled
            and (transaction is not None or status != "failed")
            and not (row["amount"] == 0 and data.get("applied_at"))
        )
    return HistoricalOrder.model_validate(data)


def funds(row: Mapping[str, Any], event: Mapping[str, Any] | None) -> dict[str, object]:
    if row["currency"] == "XTR" and row["provider"] == "stars":
        return {"stars": row["amount"]}
    if row["currency"] != "RUB" or row["provider"] not in {"platega", "manual"}:
        raise ValueError("Unexpected legacy currency or provider")
    amount = rubles(row["amount"])
    discount = rubles(row["discount_amount"])
    result: dict[str, object] = {
        "charge": Charge(base_minor=amount + discount, discount_minor=discount)
    }
    if event is not None and row["provider"] == "platega" and row["provider_charge_id"]:
        result.update(verification(event, row["provider_charge_id"], amount))
    return result


def verification(event: Mapping[str, Any], expected_id: str, amount: int) -> dict[str, object]:
    raw = event["details_json"]
    detail = json.loads(raw)
    data = detail["verification"]
    expected, actual = data["expected"], data["actual"]
    if (
        detail["mismatches"]
        or expected["transaction_id"] != expected_id
        or actual["transaction_id"] != expected_id
        or expected["currency"] != "RUB"
        or actual["currency"] != "RUB"
        or not expected["payload"]
        or expected["payload"] != actual["payload"]
        or rubles(expected["amount"]) != amount
        or rubles(actual.get("verified_order_amount", actual["amount"])) != amount
    ):
        raise ValueError("Legacy payment proof does not match the stored order")
    return {
        "verified_minor": amount,
        "received_minor": rubles(actual["amount"]),
        "verified_at": observed(event["created_at"]),
        "proof_sha256": proof(raw),
    }
