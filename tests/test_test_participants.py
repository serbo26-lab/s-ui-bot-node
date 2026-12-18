"""Explicit test customers can use public flows without receiving administrative rights."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from aiogram.types import ReplyKeyboardMarkup, User
from pydantic import ValidationError

from sui_bot.config import TelegramSettings
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.restrictions.repository import Restrictions
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.faq.views import FAQ_VIEW
from sui_bot.telegram.information.params import PUBLIC
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS
from sui_bot.telegram.trials.views import TRIAL
from sui_bot.users.store import reference_for_actor
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import Harness, create_harness
from tests.test_subscription_browser import app as app
from tests.trial_fixtures import Panel, offer

PARTICIPANT = User(id=2, is_bot=False, first_name="Example customer")
FOREIGN = User(id=3, is_bot=False, first_name="Unlisted customer")


def participant_app(base, *, panel=None):
    settings = base.settings.model_copy(update={"test_users": (PARTICIPANT.id,)})
    configured = Harness(base.bot, base.database, settings, base.session, panel=panel)
    configured.updates = base.updates
    return configured


@pytest.fixture
async def participant(tmp_path):
    base = await create_harness(tmp_path)
    return participant_app(base)


async def view_for(participant):
    return await NavigationRepository(participant.database).current(
        PARTICIPANT.id, participant.session.card_id, now=datetime.now(UTC), administrator=False
    )


def keyboard_labels(participant):
    calls = [
        call
        for call in participant.session.calls
        if isinstance(getattr(call, "reply_markup", None), ReplyKeyboardMarkup)
        and call.chat_id == PARTICIPANT.id
    ]
    return [button.text for row in calls[-1].reply_markup.keyboard for button in row]


def test_participants_default_to_administrators_and_never_grant_admin_role(tmp_path):
    original = TelegramSettings(
        token_file=tmp_path / "unused", expected_bot_id=123456789, administrators=(1,)
    )
    assert original.is_allowed_test_actor(1)
    assert not original.is_allowed_test_actor(2)
    configured = original.model_copy(update={"test_users": (2,)})
    assert configured.is_allowed_test_actor(2)
    assert not configured.is_administrator(2)
    assert not configured.is_allowed_test_actor(3)


@pytest.mark.parametrize("value", [0, -1, True, "2", 2**63])
def test_invalid_test_participant_identity_is_rejected_before_start(tmp_path, value):
    with pytest.raises(ValidationError):
        TelegramSettings(
            token_file=tmp_path / "unused",
            expected_bot_id=123456789,
            administrators=(1,),
            test_users=(value,),
        )


async def test_default_and_unlisted_test_customers_receive_no_intake_or_registration(tmp_path):
    base = await create_harness(tmp_path)
    await base.text("/start", actor=PARTICIPANT)
    assert not any(getattr(call, "chat_id", None) == 2 for call in base.session.calls)
    configured = participant_app(base)
    await configured.text("/start", actor=FOREIGN)
    assert not any(getattr(call, "chat_id", None) == 3 for call in base.session.calls)
    async with base.database.connect() as connection:
        assert await reference_for_actor(connection, 2) is None
        assert await reference_for_actor(connection, 3) is None


async def test_explicit_participant_can_start_but_admin_label_and_demo_do_not_open_admin(
    participant,
):
    await participant.text("/start", actor=PARTICIPANT)
    admin_label = (await ContentRepository(participant.database).get("menu.admin")).text
    assert admin_label not in keyboard_labels(participant)
    await participant.text(admin_label, actor=PARTICIPANT)
    await participant.click(
        "admin",
        data="demo:admin",
        actor=PARTICIPANT,
        message_id=max(participant.session.contents),
    )
    await participant.text("/admin", actor=PARTICIPANT)
    async with (
        participant.database.connect() as connection,
        connection.execute(
            "SELECT COUNT(*) FROM navigation_views WHERE actor_id=2 AND requires_admin=1"
        ) as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
    assert admin_label not in keyboard_labels(participant)


async def test_public_faq_and_support_input_keep_ordinary_customer_permissions(participant):
    entry = await participant.article("Shared help", body=RichText("Public help"))
    await participant.text("/faq", actor=PARTICIPANT)
    assert (await view_for(participant)).state.route == FAQ_VIEW
    root = await view_for(participant)
    choice = next(
        name for name, value in root.state.actions.items() if value.get("entry_id") == entry.id
    )
    await participant.click(choice, actor=PARTICIPANT)
    assert "Public help" in participant.card_text()
    assert (await view_for(participant)).state.params["entry_id"] == entry.id
    await participant.text("/support", actor=PARTICIPANT)
    await participant.click("create", actor=PARTICIPANT)
    await participant.text("Example public question", actor=PARTICIPANT)
    support = SupportRepository(participant.database)
    tickets = (await support.directory(Actor(2))).tickets
    assert len(tickets) == 1
    ticket = tickets[0].ticket
    assert ticket.subject == "Example public question"
    assert len(await support.history(Actor(2), ticket.id)) == 1
    await support.reply(
        Actor(1, True),
        ticket.id,
        Payload(RichText("Private administrative note")),
        source_key="invented-note",
        note=True,
        now=datetime.now(UTC),
    )
    await participant.text("/support", actor=PARTICIPANT)
    await participant.click("ticket_0", actor=PARTICIPANT)
    assert "Example public question" in participant.card_text()
    assert "Private administrative note" not in participant.card_text()
    assert "note" not in (await view_for(participant)).state.actions
    assert "profile" not in (await view_for(participant)).state.actions


async def test_allowed_customer_cannot_reuse_an_administrators_profile_callback(participant):
    await participant.text("/start", actor=PARTICIPANT)
    await participant.text("/admin")
    await participant.click("users")
    await participant.click("mode_all")
    directory = await participant.view()
    target = next(
        name for name, value in directory.state.actions.items() if value.get("telegram_id") == 2
    )
    await participant.click(target)
    forbidden = participant.button_data("restriction")
    await participant.click("restriction", data=forbidden, actor=PARTICIPANT)
    assert (
        await Restrictions(participant.database, participant.settings.is_administrator).history(
            1, 2
        )
        == ()
    )


async def test_information_keeps_public_navigation_for_an_explicit_test_customer(participant):
    await participant.text("/information", actor=PARTICIPANT)
    view = await view_for(participant)
    assert view.state.route == PUBLIC
    assert not view.requires_admin
    assert "visibility" not in view.state.actions
    await participant.click("refresh", actor=PARTICIPANT)
    assert (await view_for(participant)).state.route == PUBLIC


async def test_explicit_trial_customer_uses_the_same_issuance_without_admin_role(tmp_path):
    native = Panel()
    base = await create_harness(tmp_path, panel=native)
    await offer(base.database, "example")
    configured = participant_app(base, panel=native)
    await configured.text("/trial", actor=PARTICIPANT)
    assert (await view_for(configured)).state.route == TRIAL
    await configured.click("issue", actor=PARTICIPANT)
    assert (await view_for(configured)).state.route == SUBSCRIPTIONS
    assert len(native.writes) == 1
    assert native.writes[0].desc == "TGID=2 PLAN=trial TEST"
    assert not configured.settings.is_administrator(2)


async def test_owned_native_card_is_restored_after_unblock_and_restart_without_admin_role(app):
    base, server, panel = app
    server.cards[10]["desc"] = "TGID=2 PLAN=sample"
    configured = participant_app(base, panel=panel)
    await configured.text("/subscriptions", actor=PARTICIPANT)
    assert (await view_for(configured)).state.route == SUBSCRIPTIONS
    assert "Exact name 10" in configured.card_text()
    assert "Exact name 11" not in configured.card_text()
    restrictions = Restrictions(configured.database, configured.settings.is_administrator)
    blocked = await restrictions.change(
        1,
        2,
        True,
        "Example reason",
        expected_revision=0,
        command_id=uuid4().hex,
        now=datetime.now(UTC),
    )
    before = len(server.calls)
    restarted = Harness(
        configured.bot, configured.database, configured.settings, configured.session, panel=panel
    )
    restarted.updates = configured.updates
    await restarted.text("/subscriptions", actor=PARTICIPANT)
    assert len(server.calls) == before
    assert "ограничен администратором" in restarted.card_text()
    await restrictions.change(
        1,
        2,
        False,
        "Resolved",
        expected_revision=blocked.revision,
        command_id=uuid4().hex,
        now=datetime.now(UTC),
    )
    await restarted.text("/subscriptions", actor=PARTICIPANT)
    assert (await view_for(restarted)).state.route == SUBSCRIPTIONS
    assert "Exact name 10" in restarted.card_text()
    assert not restarted.settings.is_administrator(2)
