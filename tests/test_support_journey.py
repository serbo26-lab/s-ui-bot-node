"""Two ordinary accounts and one operator through the real Telegram dispatcher."""

from datetime import UTC, datetime

import pytest
from aiogram.types import User

from sui_bot.interaction.repository import InputCoordinator
from sui_bot.support.forms.store import FEATURE, cancel_context
from sui_bot.support.models import Actor, TicketUnavailable
from sui_bot.support.repository import SupportRepository
from tests.support.telegram_app import Harness, create_harness
from tests.test_support_notice_open import arriving_notice

CLIENT = User(id=201, first_name="Алина", is_bot=False, username="SampleCustomer")
OTHER = User(id=202, first_name="Борис", is_bot=False)


async def test_two_customers_one_operator_history_restart_and_close(tmp_path):
    app = await create_harness(tmp_path, test_users=(CLIENT.id, OTHER.id))
    support = SupportRepository(app.database)
    await app.text("/start", actor=CLIENT)
    await app.text("/support", actor=CLIENT)
    assert app.button_data("create")
    await app.click("create", actor=CLIENT)
    await app.text("Не удаётся подключиться с телефона", actor=CLIENT)
    assert "Сохранено" in app.card_text()
    assert "Ожидает ответа поддержки" in app.card_text()
    ticket = (await support.directory(Actor(CLIENT.id))).tickets[0].ticket
    assert ticket.subject == "Не удаётся подключиться с телефона"
    old_button = app.button_data("reply")
    old_card = app.session.card_id
    await app.text("/start", actor=OTHER)
    await app.text("/support", actor=OTHER)
    assert app.button_data("create")
    await app.click("reply", data=old_button, message_id=old_card, actor=OTHER)
    assert app.session.calls[-1].show_alert is True
    with pytest.raises(TicketUnavailable):
        await support.get(Actor(OTHER.id), ticket.id)
    assert not (await support.directory(Actor(OTHER.id))).tickets

    await arriving_notice(app)
    await app.click("open")
    assert app.button_data("note")
    await app.click("note")
    await app.text("Сначала уточнить версию приложения")
    assert "Сначала уточнить" in app.card_text()
    await app.click("reply")
    await app.text("Подскажите, пожалуйста, какую версию приложения вы используете?")
    assert (await support.get(Actor(CLIENT.id), ticket.id)).waiting_for == "user"
    await arriving_notice(app)
    await app.click("open", actor=CLIENT)
    assert "Поддержка ответила" in app.card_text()
    assert "Сначала уточнить" not in app.card_text()
    assert "Подскажите" in app.card_text()
    assert "tg://user" not in app.session.contents[app.session.card_id].model_dump_json()
    await app.click("reply", actor=CLIENT)
    restart = Harness(app.bot, app.database, app.settings, app.session)
    restart.updates = app.updates
    await restart.text("Обновила приложение. Теперь всё работает!", actor=CLIENT)
    assert (await support.get(Actor(CLIENT.id), ticket.id)).waiting_for == "admin"
    await restart.click("close_ticket", actor=CLIENT)
    await restart.click("confirm", actor=CLIENT)
    assert (await support.get(Actor(CLIENT.id), ticket.id)).status == "closed"
    await restart.text("/support", actor=CLIENT)
    await restart.click("filter_all", actor=CLIENT)
    await restart.click("ticket_0", actor=CLIENT)
    assert "Обращение закрыто" in restart.card_text()
    assert "Сначала уточнить" not in restart.card_text()
    assert restart.button_data("reopen_ticket")
    await restart.click("reopen_ticket", actor=CLIENT)
    await restart.click("confirm", actor=CLIENT)
    assert (await support.get(Actor(CLIENT.id), ticket.id)).status == "open"
    await restart.click("close_ticket", actor=CLIENT)
    await restart.click("confirm", actor=CLIENT)
    await restart.click("reopen_ticket", actor=CLIENT)
    await restart.click("confirm", actor=CLIENT)
    assert (await support.get(Actor(CLIENT.id), ticket.id)).status == "closed"
    await restart.text("/admin")
    await restart.click("support")
    await restart.click("filter_closed")
    await restart.click("ticket_0")
    assert "Сначала уточнить" in restart.card_text()
    assert "Обращение закрыто" in restart.card_text()
    await restart.click("reopen_ticket")
    await restart.click("confirm")
    await restart.click("close_ticket")
    await restart.click("confirm")
    assert (await support.get(Actor(CLIENT.id), ticket.id)).status == "closed"
    assert len(await support.history(Actor(CLIENT.id), ticket.id)) == 3
    assert len(await support.history(Actor(1, True), ticket.id)) == 4
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    for user in (CLIENT.id, OTHER.id, 1):
        assert await inputs.current(user, now=datetime.now(UTC)) is None
