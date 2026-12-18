"""Re-evaluate native trial ownership and retention before reserving an immutable order."""

from datetime import datetime

import aiosqlite

from sui_bot.orders.checkout.models import (
    PurchaseAdmission,
    PurchaseProposal,
    PurchaseUnavailable,
    RetainedTrial,
)
from sui_bot.orders.targets import TrialWindow
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.trials import store
from sui_bot.trials.retention import past_retention


def expired(window: TrialWindow, now: datetime) -> bool:
    return past_retention(window.expiry, window.retention_days, to_timestamp(now) // 1_000_000)


async def retained_trial(
    admission: PurchaseAdmission, customer_ref: str, panel_key: str, now: datetime
) -> tuple[RetainedTrial | None, TrialWindow | None]:
    value = await admission.observe_trial(customer_ref, panel_key)
    if value is None:
        return None, None
    checked = RetainedTrial.model_validate(value.model_dump(mode="python"))
    if checked.customer_ref != customer_ref or checked.panel_key != panel_key:
        raise PurchaseUnavailable()
    if expired(checked.window, now):
        return None, checked.window
    return checked, None


async def require_window(
    conn: aiosqlite.Connection, proposal: PurchaseProposal, now: datetime
) -> None:
    window = proposal.trial.window if proposal.trial else proposal.expired_trial
    if window is None:
        return
    policy = await store.settings(conn)
    if policy.retention_days != window.retention_days or expired(window, now) != (
        proposal.trial is None
    ):
        raise PurchaseUnavailable()
