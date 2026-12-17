"""Compose only with both the configured native panel and live provider runtime."""

from aiogram.utils.link import create_telegram_link

from sui_bot.config import TelegramSettings
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.orders.checkout.native import NativeAdmission
from sui_bot.orders.checkout.payment import PurchasePayments
from sui_bot.orders.checkout.service import PurchaseCheckout
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.payments.runtime.lifecycle import PaymentRuntime
from sui_bot.referrals.service import Referrals
from sui_bot.storage.database import Database
from sui_bot.telegram.catalog.checkout import CheckoutServices


def checkout_services(
    database: Database,
    panel: NativePanelClient,
    payments: PaymentRuntime,
    settings: TelegramSettings,
    username: str | None,
) -> CheckoutServices:
    if not username or payments.client is None or payments.worker is None:
        raise RuntimeError("Missing test bot username or inactive checkout runtime")
    admission = NativeAdmission(database, panel, panel.settings.key)
    return CheckoutServices(
        PurchaseCheckout(
            database,
            panel,
            panel.settings.key,
            Referrals(database),
            settings.is_allowed_test_actor,
            admission=admission,
            fence=admission.fence,
        ),
        PurchasePayments(
            database,
            InvoiceIssuer(InvoiceIntents(database), payments.client),
            payments.client.merchant_id,
            create_telegram_link(username),
            payments.worker.wake,
        ),
        payments.client,
    )
