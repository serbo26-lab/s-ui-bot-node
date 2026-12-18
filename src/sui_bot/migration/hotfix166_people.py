"""Transfer legacy identities, referral evidence and administrative restrictions."""

import sqlite3
from uuid import NAMESPACE_OID, uuid5

from sui_bot.migration.exchange import Binding, HistoricalOrder, Person, Restriction
from sui_bot.migration.hotfix166_payments import moment, observed


def people(db: sqlite3.Connection) -> tuple[Person, ...]:
    facts: dict[int, Person] = {}
    for row in db.execute("SELECT * FROM bot_analytics_users ORDER BY user_id"):
        stamp = max(row["last_seen_at"], row["last_activity_at"])
        facts[row["user_id"]] = Person.model_validate(
            {
                "identity": {
                    "telegram_id": row["user_id"],
                    "username": (row["username"] or "").lstrip("@") or None,
                    "first_name": row["first_name"] or "",
                },
                "first_seen": observed(row["first_seen_at"]),
                "last_seen": observed(stamp),
                "unreachable_at": moment(row["unreachable_at"]) if row["is_unreachable"] else None,
            }
        )
    for user, last in db.execute(
        "SELECT user_id,max(stamp) FROM ("
        "SELECT user_id,created_at AS stamp FROM payments "
        "UNION ALL SELECT user_id,updated_at FROM support_tickets "
        "UNION ALL SELECT referred_user_id,created_at FROM referrals "
        "UNION ALL SELECT referrer_user_id,created_at FROM referrals "
        "UNION ALL SELECT user_id,last_attempt_at FROM reminder_deliveries_v2"
        " UNION ALL SELECT user_id,updated_at FROM bot_user_blocks"
        ") GROUP BY user_id"
    ):
        if user not in facts:
            facts[user] = Person.model_validate(
                {
                    "identity": {"telegram_id": user, "username": None, "first_name": ""},
                    "first_seen": None,
                    "last_seen": observed(last),
                }
            )
    return tuple(facts[key] for key in sorted(facts))


def referrals(db: sqlite3.Connection) -> tuple[Binding, ...]:
    return tuple(
        Binding(invitee=row[0], inviter=row[1], at=observed(row[2]))
        for row in db.execute(
            "SELECT referred_user_id,referrer_user_id,created_at FROM referrals ORDER BY id"
        )
    )


def link_qualifications(
    db: sqlite3.Connection, orders: tuple[HistoricalOrder, ...]
) -> tuple[tuple[HistoricalOrder, ...], int]:
    pending: dict[str, sqlite3.Row] = {}
    unknown = 0
    for row in db.execute(
        "SELECT referred_user_id,qualifying_payment_id,qualified_at FROM referrals "
        "WHERE status='qualified' ORDER BY id"
    ):
        if row["qualifying_payment_id"] is None or row["qualified_at"] is None:
            unknown += 1
        else:
            pending[str(row["qualifying_payment_id"])] = row
    result: list[HistoricalOrder] = []
    for order in orders:
        row = pending.pop(order.id, None)
        if row is not None and order.qualification_at is None:
            at = observed(row["qualified_at"])
            if (
                order.owner == row["referred_user_id"]
                and order.applied_at is not None
                and at >= order.applied_at
                and (order.verified_at or order.manual_at)
                and order.charge
                and order.charge.amount_minor > 0
                and not order.unresolved
            ):
                order = HistoricalOrder.model_validate(
                    order.model_dump() | {"qualification_at": at}
                )
            else:
                unknown += 1
        result.append(order)
    return tuple(result), unknown + len(pending)


def restriction_history(db: sqlite3.Connection) -> tuple[Restriction, ...]:
    result: list[Restriction] = []
    latest = {}
    for row in db.execute(
        "SELECT * FROM bot_user_block_events WHERE event_type IN ('blocked','unblocked') "
        "ORDER BY created_at,id"
    ):
        active = row["event_type"] == "blocked"
        latest[row["user_id"]] = (active, row["created_at"])
        result.append(
            Restriction(
                id=uuid5(NAMESPACE_OID, f"hotfix166:restriction-event:{row['id']}").hex,
                actor=row["actor_id"],
                customer=row["user_id"],
                blocked=active,
                reason=row["reason"] or "",
                at=observed(row["created_at"]),
            )
        )
    for row in db.execute("SELECT * FROM bot_user_blocks ORDER BY user_id"):
        person, active = row["user_id"], bool(row["is_active"])
        if person in latest and latest[person][0] == active:
            continue
        prefix = "blocked" if active else "unblocked"
        result.append(
            Restriction(
                id=uuid5(NAMESPACE_OID, f"hotfix166:restriction-state:{person}").hex,
                actor=row[prefix + "_by"],
                customer=person,
                blocked=active,
                reason=row["reason"] or "",
                at=observed(row[prefix + "_at"]),
            )
        )
    return tuple(result)
