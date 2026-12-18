"""Registered destinations own input policy independently of feature route names."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.methods import AnswerCallbackQuery
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.models import InputUnavailable
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher


@pytest.fixture
async def application(tmp_path):
    database = Database(tmp_path / "navigation.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    await content.seed({"navigation.unavailable": RichText("Unavailable")})
    navigation = NavigationRepository(database)
    now = datetime.now(UTC)
    view = await navigation.create(
        42,
        42,
        ViewState(route="example.form", actions={"begin": {}, "page": {}}),
        now=now,
    )
    await navigation.bind(view.token, 42, 42, 10, now=now)
    bot, before, handler = AsyncMock(spec=Bot), AsyncMock(), AsyncMock(return_value=None)
    controller = NavigationController(
        ScreenPublisher(bot, navigation),
        content,
        ActorLocks(),
        lambda actor: actor == 42,
        lambda actor: False,
        before_action=before,
    )
    return SimpleNamespace(
        bot=bot, controller=controller, view=view, before=before, handler=handler, now=now
    )


async def click(application, name):
    query = CallbackQuery(
        id="synthetic-query",
        from_user=User(id=42, is_bot=False, first_name="Example"),
        chat_instance="synthetic-chat",
        data=callback_data(application.view.token, name),
        message=Message(message_id=10, date=application.now, chat=Chat(id=42, type="private")),
    ).as_(application.bot)
    await application.controller.callback(query, Update(update_id=200, callback_query=query))


@pytest.mark.parametrize(
    "policy,action,ends_input",
    [
        ({}, "page", True),
        ({}, "close", False),
        ({"input_actions": frozenset({"begin"})}, "begin", False),
        ({"input_actions": frozenset({"begin"})}, "page", True),
        ({"preserves_input": True}, "page", False),
        ({"preserves_input": True}, "close", False),
    ],
)
async def test_registered_policy_selects_cancellation_and_retains_the_real_update_id(
    application, policy, action, ends_input
):
    application.controller.register("example.form", application.handler, **policy)
    await click(application, action)
    application.handler.assert_awaited_once()
    if ends_input:
        application.before.assert_awaited_once()
        assert application.before.await_args.args[0].source_update_id == 200
    else:
        application.before.assert_not_awaited()


async def test_preserving_input_never_bypasses_current_route_authorization(application):
    application.controller.register(
        "example.form", application.handler, requires_admin=True, preserves_input=True
    )
    await click(application, "begin")
    application.before.assert_not_awaited()
    application.handler.assert_not_awaited()
    application.bot.assert_awaited_once()
    answer = application.bot.await_args.args[0]
    assert isinstance(answer, AnswerCallbackQuery)
    assert answer.show_alert is True


async def test_stale_input_cancellation_stops_destination_dispatch(application):
    application.controller.register("example.form", application.handler)
    application.before.side_effect = InputUnavailable()
    await click(application, "page")
    application.handler.assert_not_awaited()
    assert application.bot.await_args.args[0].show_alert is True


async def test_input_action_registration_is_a_snapshot_not_an_external_mutable_set(application):
    actions = {"begin"}
    application.controller.register("example.form", application.handler, input_actions=actions)
    actions.add("page")
    await click(application, "page")
    application.before.assert_awaited_once()


@pytest.mark.parametrize("failure", [False, True])
async def test_declared_long_action_is_acknowledged_once_before_handler(application, failure):
    async def handle(*args):
        application.bot.assert_awaited_once()
        answer = application.bot.await_args.args[0]
        assert isinstance(answer, AnswerCallbackQuery)
        assert not answer.show_alert
        if failure:
            raise InputUnavailable()
        return None

    application.handler.side_effect = handle
    application.controller.register(
        "example.form", application.handler, acknowledge_early={"begin"}
    )
    await click(application, "begin")
    application.bot.assert_awaited_once()
    if failure:
        application.bot.send_message.assert_awaited_once()
        assert application.bot.send_message.await_args.args[:2] == (42, "Unavailable")
    else:
        application.bot.send_message.assert_not_awaited()


async def test_early_ack_policy_never_dispatches_a_forbidden_administrative_action(application):
    application.controller.register(
        "example.form", application.handler, acknowledge_early={"begin"}, requires_admin=True
    )
    await click(application, "begin")
    application.handler.assert_not_awaited()
    application.bot.assert_awaited_once()
    assert application.bot.await_args.args[0].show_alert is True
