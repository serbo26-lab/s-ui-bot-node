"""Schema 29 upgrades retain the original wire attempts and existing verified money."""

from dataclasses import replace

import aiosqlite
import pytest

from sui_bot.payments.recovery.service import PaymentRecovery
from sui_bot.storage import migrations
from tests.recovery_fixtures import ACTOR
from tests.test_catalog_drafts import NOW
from tests.test_invoice_expiry_upgrade import assert_preserved, predecessor, versions
from tests.test_payment_evidence import OTHER, Reader
from tests.test_platega_verification import observation


async def schema29(tmp_path, monkeypatch):
    store, selected, paid = await predecessor(tmp_path, monkeypatch)
    with monkeypatch.context() as prior:
        prior.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:29])
        await migrations.migrate(store.database)
    return store, selected, paid


async def test_schema29_upgrade_preserves_prior_checksums_attempts_and_paid_receipt(
    tmp_path, monkeypatch
):
    store, selected, paid = await schema29(tmp_path, monkeypatch)
    before = await versions(store.database)
    await migrations.migrate(store.database)
    after = await versions(store.database)
    assert after[:29] == before
    assert after[-1][0] == 30
    await assert_preserved(store, selected, paid)
    service = PaymentRecovery(store.database, lambda actor: actor == ACTOR)
    expected = paid.reference.expected
    wire = {
        "id": OTHER,
        "mechantId": str(expected.merchant_id),
        "payload": expected.payload,
        "status": "CONFIRMED",
        "paymentDetails": {"amount": 90, "currency": "RUB"},
    }
    result = await service.recover(
        ACTOR,
        paid.reference.order_id,
        paid.reference.customer_ref,
        OTHER,
        Reader(observation(wire)),
        now=NOW,
    )
    assert result.receipt == paid
    await assert_preserved(store, selected, paid)


async def test_interrupted_schema30_rolls_back_ddl_and_retries_without_touching_money(
    tmp_path, monkeypatch
):
    store, selected, paid = await schema29(tmp_path, monkeypatch)
    before = await versions(store.database)
    latest = migrations.MIGRATIONS[29]
    failing = replace(latest, statements=latest.statements[:2] + ("SELECT missing_recovery_probe",))
    with monkeypatch.context() as interrupted:
        interrupted.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:29] + (failing,))
        with pytest.raises(aiosqlite.OperationalError, match="missing_recovery_probe"):
            await migrations.migrate(store.database)
    assert await versions(store.database) == before
    async with (
        store.database.connect() as connection,
        connection.execute(
            "SELECT name FROM sqlite_master WHERE name='payment_recovery_observations'"
        ) as cursor,
    ):
        assert await cursor.fetchone() is None
    await assert_preserved(store, selected, paid)
    await migrations.migrate(store.database)
    await assert_preserved(store, selected, paid)
