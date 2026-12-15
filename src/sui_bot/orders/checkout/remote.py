"""Checkout delegates new-trial ownership and write readiness to bot application policy."""

from sui_bot.orders.checkout.models import PurchaseAdmission, PurchaseUnavailable, RetainedTrial


async def retained_trial(
    admission: PurchaseAdmission, customer_ref: str, panel_key: str
) -> RetainedTrial | None:
    value = await admission.retained_trial(customer_ref, panel_key)
    if value is None:
        return None
    checked = RetainedTrial.model_validate(value.model_dump(mode="python"))
    if checked.customer_ref != customer_ref or checked.panel_key != panel_key:
        raise PurchaseUnavailable()
    return checked
