"""Known messaging failures do not create identities or change commercial audiences."""

from datetime import timedelta

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError
from aiogram.methods import EditMessageText, SendMessage

from sui_bot.broadcasts.audiences import Audience, BroadcastAudience
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from sui_bot.telegram.delivery.models import DeliveryUnavailable
from sui_bot.users.availability import KnownUsers, record
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_broadcast_audiences import components
from tests.test_direct_message_upgrade import snapshot
from tests.test_telegram_delivery import LEASE_TIME, NOW, enqueue
from tests.test_telegram_delivery import delivery as delivery


async def known_customer(database, identifier=42):
    users = CustomerRepository(database)
    await users.observe(
        TelegramIdentity(telegram_id=identifier, username=None, first_name="Alice"), NOW
    )
    return users


async def test_messaging_facts_and_private_interaction_use_the_same_known_user_registry(delivery):
    users = await known_customer(delivery.database)
    known = KnownUsers(delivery.database)
    async with delivery.database.transaction() as connection:
        await record(connection, 42, reachable=False, at=NOW + timedelta(seconds=2))
        await record(connection, 999, reachable=False, at=NOW + timedelta(seconds=2))
    assert (await known.read())[0].unreachable
    assert await users.get(999) is None
    await users.observe(
        TelegramIdentity(telegram_id=42, username=None, first_name="Alice"),
        NOW + timedelta(seconds=3),
    )
    assert not (await known.read())[0].unreachable
    async with delivery.database.transaction() as connection:
        await record(connection, 42, reachable=False, at=NOW + timedelta(seconds=4))
        await record(connection, 42, reachable=True, at=NOW + timedelta(seconds=5))
        await record(connection, 42, reachable=False, at=NOW + timedelta(seconds=1))
    assert not (await known.read())[0].unreachable


@pytest.mark.parametrize(
    "error_type", [TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError]
)
async def test_only_a_definite_forbidden_new_send_records_unreachability(delivery, error_type):
    await known_customer(delivery.database)
    job = await enqueue(delivery)
    delivery.clock.now += timedelta(seconds=1)
    delivery.bot.side_effect = error_type(SendMessage(chat_id=42, text="Example"), "Example")
    outcome = await delivery.runner.next(job.id)
    assert (await KnownUsers(delivery.database).read())[0].unreachable == (
        error_type is TelegramForbiddenError
    )
    assert outcome.phase == ("ambiguous" if error_type is TelegramNetworkError else "failed")
    if error_type is TelegramForbiddenError:
        assert outcome.outcome_code == "recipient_unreachable"


async def test_fixed_target_rejection_and_lost_claim_cannot_change_messaging_availability(delivery):
    await known_customer(delivery.database)
    request = EditMessageText(chat_id=42, message_id=9, text="Example")
    job = await enqueue(delivery, [request])
    delivery.clock.now += timedelta(seconds=1)
    delivery.bot.side_effect = TelegramForbiddenError(request, "Example")
    await delivery.runner.next(job.id)
    assert not (await KnownUsers(delivery.database).read())[0].unreachable
    fresh = await enqueue(delivery, reference="another-request")
    claim = await delivery.repository.claim(fresh.id, now=NOW)
    await delivery.repository.recover(fresh.id, now=NOW + LEASE_TIME)
    with pytest.raises(DeliveryUnavailable):
        await delivery.repository.finish(
            claim, "failed", "recipient_unreachable", not_before=NOW + LEASE_TIME
        )
    assert not (await KnownUsers(delivery.database).read())[0].unreachable


async def test_known_unreachable_is_excluded_only_from_the_agreed_known_audience(delivery):
    await known_customer(delivery.database, 2)
    async with delivery.database.transaction() as connection:
        await record(connection, 2, reachable=False, at=NOW + timedelta(seconds=1))
    original, _, _, _, _ = components()
    source = BroadcastAudience(original.access, KnownUsers(delivery.database), lambda _: False)
    paid = await source.observe(Audience.PAID, now=NOW)
    assert 2 in paid.recipients
    assert paid.unreachable_warning == 1
    known = await source.observe(Audience.KNOWN, now=NOW)
    assert known.recipients == ()
    assert known.excluded_unreachable == 1


async def test_schema44_upgrade_preserves_every_previous_value_and_applied_checksum(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "prior-bot.sqlite")
    with monkeypatch.context() as prior:
        prior.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:44])
        await migrations.migrate(database)
    await known_customer(database)
    before = await snapshot(database)
    with monkeypatch.context() as checked:
        checked.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:45])
        await migrations.migrate(database)
        await migrations.migrate(database)
    after = await snapshot(database)
    assert set(after) == set(before)
    for name in before.keys() - {"customers", "schema_migrations"}:
        assert after[name] == before[name]
    assert [row[:-2] for row in after["customers"][1]] == before["customers"][1]
    assert [row[-2:] for row in after["customers"][1]] == [(None, None)]
    assert after["schema_migrations"][1][:-1] == before["schema_migrations"][1]
    assert after["schema_migrations"][1][-1][0] == 45
