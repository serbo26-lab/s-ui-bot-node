"""Invented provider account, native SQL and an explicit controllable clock."""

from datetime import timedelta
from types import SimpleNamespace

from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.reconciliation import observations
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.payments.reconciliation.service import ProviderReconciler
from tests.callback_fixtures import encoded_callback, receive
from tests.recovery_fixtures import observation
from tests.test_catalog_drafts import NOW
from tests.test_payment_evidence import MERCHANT, Reader


def system(issuance, *, reader=None):
    work = ReconciliationWork(issuance.orders.database, MERCHANT)
    # Invoice fixture commits its result at NOW + 1 second.
    times = [NOW + timedelta(seconds=1)]
    reader = reader or Reader(observation(issuance))
    return SimpleNamespace(
        work=work,
        reader=reader,
        times=times,
        service=ProviderReconciler(work, reader, clock=lambda: times[0]),
    )


async def enqueue(issuance, settings, **changes):
    inbox = CallbackInbox(issuance.orders.database, settings.credentials())
    return await receive(inbox, content=encoded_callback(**changes))


async def latest(context, transaction_id):
    async with context.work.database.connect() as connection:
        return await observations.latest(connection, context.work.merchant_id, transaction_id)
