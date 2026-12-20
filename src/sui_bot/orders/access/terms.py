"""Exact renewal and tariff-change policy. Never derive paid time from UI navigation."""

import re
from datetime import timedelta

from sui_bot.catalog.models import PeriodTerms
from sui_bot.integrations.panel.native.changes import ExistingEdit, can_preserve, fingerprint
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.orders.application.models import ApplicationUnavailable
from sui_bot.orders.models import NativeOrderSnapshot, OrderKind

DAY = 86400
PLAN = re.compile(r"(?<!\S)(?:PLAN|PERIOD|PERIOD_DAYS)=\S+")


def renewable(expiry: int, now: int, window: int) -> bool:
    return expiry > 0 and expiry <= now + window * DAY and (window > 0 or expiry <= now)


def remaining(expiry: int, now: int) -> timedelta | None:
    if expiry <= now:
        return None
    try:
        return timedelta(seconds=expiry - now)
    except OverflowError:
        raise ApplicationUnavailable() from None


def quota_mode(auto_reset: bool, volume: int | None) -> str:
    if auto_reset:
        return "cycle"
    return "finite" if volume else "unlimited"


def schedule(
    card: NativeClient, terms: PeriodTerms, kind: OrderKind, now: int, full: bool
) -> tuple[int, int, bool]:
    old = quota_mode(card.auto_reset, card.volume)
    new = quota_mode(terms.auto_reset, terms.quota_bytes)
    reset = full or (kind == OrderKind.RENEW and old != new)
    quota = terms.quota_bytes or 0
    if kind == OrderKind.RENEW and old == new == "finite":
        quota += card.volume
    next_reset = 0
    if new == "cycle":
        if old == "cycle" and not full and card.next_reset > now:
            next_reset = card.next_reset
        else:
            next_reset = now + (terms.reset_days or 0) * DAY
            if old == "cycle" and kind == OrderKind.RENEW:
                # A statistics write or a manual rollover can precede the job.
                reset = not card.usage_cycle_open
    return quota, next_reset, reset


def scheduled_boundary(
    card: NativeClient, snapshot: NativeOrderSnapshot, now: int, reset: bool
) -> int | None:
    if (
        reset
        and snapshot.kind == OrderKind.RENEW
        and card.auto_reset
        and snapshot.terms.auto_reset
        and 0 < card.next_reset <= now
    ):
        return card.next_reset
    return None


def require_capacity(card: NativeClient, paid: bool, quota: int, reset: bool) -> None:
    if (
        paid
        and not card.enable
        and not (card.guarded_write and card.pause_version and card.save_revision)
    ):
        # An unchanged legacy flag cannot rule out a later explicit disable.
        raise ApplicationUnavailable()
    if not reset and (not can_preserve(card) or (paid and quota and card.up + card.down >= quota)):
        raise ApplicationUnavailable()


def destination(
    card: NativeClient, snapshot: NativeOrderSnapshot, *, now: int, full: bool
) -> ExistingEdit:
    kind, terms, target = snapshot.kind, snapshot.terms, snapshot.target
    if (
        card.id != target.client_id
        or card.name != target.client_name
        or fingerprint(card) != target.client_fingerprint
        or card.delay_start
    ):
        raise ApplicationUnavailable()
    if kind == OrderKind.RENEW and card.expiry > 0 and not full:
        expiry = max(now, card.expiry) + terms.days * DAY
    elif kind == OrderKind.CHANGE and full == (card.expiry <= now):
        expiry = now + terms.days * DAY if full else card.expiry
    else:
        raise ApplicationUnavailable()
    quota, next_reset, reset = schedule(card, terms, kind, now, full)
    paid = snapshot.charge.amount_minor > 0
    require_capacity(card, paid, quota, reset)
    desc = PLAN.sub("", card.desc).strip()
    desc += f" PLAN={snapshot.offer_key} PERIOD={snapshot.period_key} PERIOD_DAYS={terms.days}"
    return ExistingEdit(
        client_id=card.id,
        name=card.name,
        created_at=card.created_at,
        before=fingerprint(card),
        desc=desc,
        group=target.group_name,
        enable=card.enable or paid,
        require_quota=paid,
        pause_version=card.pause_version if paid and not card.enable else None,
        delay_start=False,
        expiry=expiry,
        volume=quota,
        auto_reset=terms.auto_reset,
        reset_days=terms.reset_days or 0,
        next_reset=next_reset,
        reset=reset,
        scheduled_reset=scheduled_boundary(card, snapshot, now, reset),
        up=card.up,
        down=card.down,
        total_up=card.total_up,
        total_down=card.total_down,
    )
