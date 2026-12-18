"""Provider orchestration commits one claim and never repeats an uncertain send."""

import asyncio
import traceback
from contextlib import asynccontextmanager
from datetime import timedelta

import aiosqlite
import pytest

from sui_bot.features.models import Feature
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.orders.models import OrderDisabled, OrderKind
from sui_bot.payments.issuance.models import (
    CreationPhase,
    CreationUncertain,
    InvoiceConflict,
    InvoiceUnavailable,
    Uncertainty,
)
from sui_bot.payments.issuance.repository import InvoiceIntents
from sui_bot.payments.issuance.service import InvoiceIssuer
from sui_bot.storage.database import Database
from tests.invoice_fixtures import CHECKOUT, PARAMETERS, Creator, count, get, issue, result
from tests.invoice_fixtures import issuance as issuance
from tests.support.payment_ledger import PaymentEvidenceLedger
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_orders import reserve
from tests.test_payment_evidence import MERCHANT, TRANSACTION


async def test_happy_path_records_url_and_reference_together_and_restart_never_resends(issuance):
    invoice = await issue(issuance)
    issued = await get(issuance)
    assert issued.phase == CreationPhase.ISSUED
    assert issued.invoice == invoice
    assert issued.invoice.checkout_url.get_secret_value() == CHECKOUT
    assert issued.completed_at == NOW + timedelta(seconds=1)
    reference = await issuance.payments.reference(issuance.order.id, issuance.orders.customer)
    assert reference.expected.transaction_id == invoice.transaction_id
    assert reference.expected.payload == issued.request.payload
    assert await issuance.payments.receipt(issuance.order.id, issuance.orders.customer) is None
    restarted = InvoiceIssuer(
        InvoiceIntents(Database(issuance.orders.database.path)), issuance.creator
    )
    assert await issue(issuance, restarted) == invoice
    assert len(issuance.creator.calls) == 1
    assert await count(issuance, "commercial_order_holds") == 1


async def test_provider_call_observes_committed_claim_and_no_sql_writer_is_held(issuance):
    class ObservingCreator(Creator):
        async def create(self, request, *, content):
            current = await get(issuance)
            assert current.phase == CreationPhase.REQUESTED
            assert current.content == content == issuance.prepared.content
            async with issuance.orders.database.transaction() as connection:
                await connection.execute(
                    "UPDATE customers SET first_name='Writer' WHERE telegram_id=100"
                )
            return await super().create(request, content=content)

    creator = ObservingCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    async with asyncio.timeout(2):
        invoice = await issue(issuance, issuer)
    assert invoice.transaction_id == result().transaction_id
    assert len(creator.calls) == 1


async def test_parallel_clicks_never_send_a_second_create_request(issuance):
    entered, finish = asyncio.Event(), asyncio.Event()

    class PausedCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            entered.set()
            await finish.wait()
            return result()

    creator = PausedCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    first = asyncio.create_task(issue(issuance, issuer))
    await asyncio.wait_for(entered.wait(), 2)
    try:
        outcomes = await asyncio.gather(
            *(issue(issuance, issuer) for _ in range(5)), return_exceptions=True
        )
        assert all(isinstance(value, CreationUncertain) for value in outcomes)
    finally:
        finish.set()
        await first
    assert len(creator.calls) == 1
    assert await issue(issuance, issuer) == result()


async def test_crash_after_claim_but_before_send_is_not_proof_of_non_creation(issuance):
    claim = await issuance.intents.claim(issuance.order.id, issuance.orders.customer, now=NOW)
    assert claim.send is True
    restarted = InvoiceIssuer(
        InvoiceIntents(Database(issuance.orders.database.path)), issuance.creator
    )
    with pytest.raises(CreationUncertain):
        await issue(issuance, restarted)
    assert issuance.creator.calls == []
    assert (await get(issuance)).phase == CreationPhase.REQUESTED


@pytest.mark.parametrize(
    "failure", [PlategaError("transport_error"), RuntimeError("synthetic-secret")]
)
async def test_provider_failure_persists_unknown_and_never_resends(issuance, failure):
    class FailedCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            raise failure

    creator = FailedCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    with pytest.raises(CreationUncertain) as caught:
        await issue(issuance, issuer)
    assert "synthetic-secret" not in "".join(traceback.format_exception(caught.value))
    uncertain = await get(issuance)
    assert uncertain.phase == CreationPhase.UNKNOWN
    assert uncertain.uncertainty == Uncertainty.PROVIDER
    with pytest.raises(CreationUncertain):
        await issue(issuance, issuer)
    assert len(creator.calls) == 1
    assert await count(issuance, "payment_references") == 0


async def test_malformed_provider_success_is_an_unknown_outcome(issuance):
    class InvalidCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            return result(expires_in_seconds=True)

    creator = InvalidCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    with pytest.raises(CreationUncertain):
        await issue(issuance, issuer)
    assert (await get(issuance)).uncertainty == Uncertainty.PROVIDER
    assert await count(issuance, "payment_references") == 0


async def test_cancellation_during_provider_call_retains_the_claim(issuance):
    class CancelledCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            raise asyncio.CancelledError

    creator = CancelledCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    with pytest.raises(asyncio.CancelledError):
        await issue(issuance, issuer)
    assert (await get(issuance)).phase == CreationPhase.REQUESTED
    with pytest.raises(CreationUncertain):
        await issue(issuance, issuer)
    assert len(creator.calls) == 1


async def test_failed_result_commit_rolls_back_the_payment_reference_too(issuance):
    async with issuance.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_test_issue BEFORE UPDATE ON invoice_creation_intents "
            "WHEN NEW.phase='issued' BEGIN SELECT RAISE(ABORT,'Synthetic failure'); END"
        )
    with pytest.raises(CreationUncertain):
        await issue(issuance)
    value = await get(issuance)
    assert value.phase == CreationPhase.UNKNOWN
    assert value.uncertainty == Uncertainty.LOCAL_COMMIT
    assert await count(issuance, "payment_references") == 0
    assert await count(issuance, "commercial_order_holds") == 1
    with pytest.raises(CreationUncertain):
        await issue(issuance)
    assert len(issuance.creator.calls) == 1


async def test_marker_write_failure_still_keeps_a_safe_requested_phase(issuance, monkeypatch):
    async def cannot_mark(*args):
        raise OSError("synthetic-private-diagnostic")

    class FailedCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            raise PlategaError("transport_error")

    monkeypatch.setattr(issuance.intents, "unknown", cannot_mark)
    creator = FailedCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    with pytest.raises(CreationUncertain) as caught:
        await issue(issuance, issuer)
    assert "synthetic-private-diagnostic" not in "".join(traceback.format_exception(caught.value))
    assert (await get(issuance)).phase == CreationPhase.REQUESTED
    with pytest.raises(CreationUncertain):
        await issue(issuance, issuer)
    assert len(creator.calls) == 1


async def test_cancellation_after_result_sql_writes_rolls_back_everything(issuance, monkeypatch):
    original = issuance.orders.database.transaction
    cancel_result = False

    @asynccontextmanager
    async def transaction():
        async with original() as connection:
            yield connection
            if cancel_result:
                raise asyncio.CancelledError

    class CancellingCreator(Creator):
        async def create(self, request, *, content):
            nonlocal cancel_result
            cancel_result = True
            return await super().create(request, content=content)

    monkeypatch.setattr(issuance.orders.database, "transaction", transaction)
    creator = CancellingCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    with pytest.raises(asyncio.CancelledError):
        await issue(issuance, issuer)
    cancel_result = False
    assert (await get(issuance)).phase == CreationPhase.REQUESTED
    assert await count(issuance, "payment_references") == 0
    with pytest.raises(CreationUncertain):
        await issue(issuance, issuer)
    assert len(creator.calls) == 1


@pytest.mark.parametrize(
    "kind,feature",
    [
        (OrderKind.PURCHASE, Feature.CATALOG),
        (OrderKind.RENEW, Feature.RENEW),
        (OrderKind.CHANGE, Feature.CHANGE),
    ],
)
async def test_disabling_a_new_action_before_claim_prevents_the_external_call(
    orders, kind, feature
):
    order = await reserve(orders, kind=kind)
    intents = InvoiceIntents(orders.database)
    await intents.prepare(order.id, orders.customer, PARAMETERS, now=NOW)
    policy = await orders.policy.get()
    await orders.policy.configure(feature, False, expected_revision=policy.revision)
    creator = Creator()
    issuer = InvoiceIssuer(intents, creator, clock=lambda: NOW)
    with pytest.raises(OrderDisabled):
        await issuer.issue(order.id, orders.customer)
    assert creator.calls == []
    assert (await intents.get(order.id, orders.customer)).phase == CreationPhase.PREPARED


async def test_disabling_sales_after_issue_does_not_cancel_the_existing_invoice(issuance):
    invoice = await issue(issuance)
    policy = await issuance.orders.policy.get()
    await issuance.orders.policy.configure(
        Feature.CATALOG, False, expected_revision=policy.revision
    )
    assert await issue(issuance) == invoice
    assert len(issuance.creator.calls) == 1


async def test_disabling_sales_while_provider_is_running_still_records_its_result(issuance):
    class DisableCreator(Creator):
        async def create(self, request, *, content):
            policy = await issuance.orders.policy.get()
            await issuance.orders.policy.configure(
                Feature.CATALOG, False, expected_revision=policy.revision
            )
            return await super().create(request, content=content)

    creator = DisableCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    invoice = await issue(issuance, issuer)
    assert (await get(issuance)).phase == CreationPhase.ISSUED
    assert invoice == result()


@pytest.mark.parametrize("when", ["before_prepare", "before_claim"])
async def test_an_existing_payment_reference_always_prevents_new_creation(orders, when):
    order = await reserve(orders)
    intents = InvoiceIntents(orders.database)
    if when == "before_claim":
        await intents.prepare(order.id, orders.customer, PARAMETERS, now=NOW)
    payments = PaymentEvidenceLedger(orders.database)
    await payments.register(order.id, orders.customer, TRANSACTION, MERCHANT, now=NOW)
    creator = Creator()
    issuer = InvoiceIssuer(intents, creator, clock=lambda: NOW)
    operation = (
        intents.prepare(order.id, orders.customer, PARAMETERS, now=NOW)
        if when == "before_prepare"
        else issuer.issue(order.id, orders.customer)
    )
    with pytest.raises(InvoiceConflict):
        await operation
    assert creator.calls == []


async def test_foreign_customer_cannot_read_prepare_or_issue_another_invoice(issuance):
    with pytest.raises(InvoiceUnavailable):
        await issuance.intents.get(issuance.order.id, issuance.orders.other)
    with pytest.raises(InvoiceUnavailable):
        await issuance.intents.prepare(
            issuance.order.id, issuance.orders.other, PARAMETERS, now=NOW
        )
    with pytest.raises(InvoiceUnavailable):
        await issuance.issuer.issue(issuance.order.id, issuance.orders.other)
    assert issuance.creator.calls == []


async def test_a_create_response_saying_confirmed_still_cannot_record_money(issuance):
    class FastCreator(Creator):
        async def create(self, request, *, content):
            self.calls.append((request, content))
            return result(status="CONFIRMED")

    creator = FastCreator()
    issuer = InvoiceIssuer(issuance.intents, creator, clock=lambda: NOW)
    await issue(issuance, issuer)
    assert await count(issuance, "payment_receipts") == 0


async def test_failed_claim_commit_does_not_call_the_provider_and_can_retry_safely(issuance):
    async with issuance.orders.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_test_claim BEFORE UPDATE ON invoice_creation_intents "
            "WHEN NEW.phase='requested' BEGIN SELECT RAISE(ABORT,'Synthetic claim failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError, match="Synthetic claim failure"):
        await issue(issuance)
    assert issuance.creator.calls == []
    assert (await get(issuance)).phase == CreationPhase.PREPARED
    async with issuance.orders.database.transaction() as connection:
        await connection.execute("DROP TRIGGER reject_test_claim")
    await issue(issuance)
    assert len(issuance.creator.calls) == 1


async def test_unknown_diagnostic_cannot_downgrade_an_issued_result(issuance):
    await issue(issuance)
    issued = await get(issuance)
    marked = await issuance.intents.unknown(
        issuance.order.id, issuance.orders.customer, Uncertainty.LOCAL_COMMIT
    )
    assert marked == issued


async def test_naive_time_cannot_commit_a_claim_or_send_to_the_provider(issuance):
    naive = NOW.replace(tzinfo=None)
    issuer = InvoiceIssuer(issuance.intents, issuance.creator, clock=lambda: naive)
    with pytest.raises(ValueError, match="timezone"):
        await issue(issuance, issuer)
    assert issuance.creator.calls == []
    assert (await get(issuance)).phase == CreationPhase.PREPARED
