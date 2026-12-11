"""Exercise native presentation, authorization, fallback and navigation."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteMessage, SendWidget
from aiogram.types import Chat, Message, User

from sui_bot.config import TelegramSettings
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.prototype import cards
from sui_bot.prototype.copy import Copy
from sui_bot.prototype.handlers import Handlers, router
from sui_bot.prototype.presenter import Presenter
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.widgets import can_copy, widget_data, widget_html


@pytest.fixture
async def presentation(tmp_path: Path) -> tuple[Presenter, AsyncMock]:
    database = Database(tmp_path / "prototype.sqlite")
    await migrate(database)
    store = ContentRepository(database)
    path = Path(__file__).parent.parent / "resources" / "prototype.ru.json"
    resources = json.loads(path.read_text(encoding="utf-8"))
    await store.seed({key: RichText(value["text"]) for key, value in resources.items()})
    bot = AsyncMock(spec=Bot)
    return Presenter(bot, Copy(store)), bot


def test_widget_template_and_copy_boundaries() -> None:
    assert "textContent" in widget_html()
    assert "innerHTML" not in widget_html()
    assert can_copy("a" * 256)
    assert not can_copy("a" * 257)
    assert can_copy("🌐" * 128)
    assert not can_copy("🌐" * 129)
    assert not can_copy("")
    assert json.loads(widget_data({"title": "Test"}))["title"] == "Test"
    with pytest.raises(ValueError, match="state"):
        widget_data({"title": "я" * 600})
    with (
        patch("sui_bot.telegram.widgets.Path.read_text", return_value="x" * 32769),
        pytest.raises(ValueError, match="template"),
    ):
        widget_html()


async def test_every_card_fits_widget_limits_and_has_matching_text_fallback(presentation) -> None:
    presenter, bot = presentation
    for kind in ("catalog", "subscription", "month", "year"):
        await presenter.card(1, kind)
        payload = bot.send_widget.await_args.kwargs
        data = json.loads(payload["chat_data"])
        assert data["title"]
        assert data["actions"]
        await presenter.card(1, kind, text_only=True)
        assert data["title"] in bot.send_message.await_args.args[1]
    catalog = await cards.catalog(presenter.copy)
    assert len(catalog.actions) == 2
    assert catalog.actions[0][1] == "demo:invoice:month"


async def test_rejected_widget_falls_back_to_full_text(presentation) -> None:
    presenter, bot = presentation
    bot.send_widget.side_effect = TelegramBadRequest(
        method=SendWidget(chat_id=1, html="fixture"), message="widget unsupported"
    )
    await presenter.card(1, "catalog")
    bot.send_message.assert_awaited_once()
    buttons = bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard
    assert buttons[0][0].text == "30 дней · 100 ₽"


async def test_faq_return_depends_on_actual_origin(presentation) -> None:
    presenter, bot = presentation
    await presenter.rich(1, "faq", "subscription")
    first = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert first.blocks[-1].buttons[0].callback_data == "demo:subscription"
    await presenter.rich(1, "faq")
    second = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert second.blocks[-1].buttons[0].callback_data == "demo:menu"
    await presenter.rich(1, "support")
    assert bot.send_rich_message.await_count == 3


async def test_short_and_long_links_are_complete(presentation) -> None:
    presenter, bot = presentation
    await presenter.links(1)
    short = bot.send_message.await_args
    assert short.kwargs["reply_markup"].inline_keyboard[0][0].copy_text is not None
    long_url = "https://example.test/" + "x" * 300
    await presenter.copy.repository.update("subscription.demo_url", RichText(long_url), 1)
    await presenter.links(1)
    long = bot.send_message.await_args
    assert long.args[1] == long_url
    assert len(long.kwargs["reply_markup"].inline_keyboard) == 1


async def test_menu_order_and_sql_copy(presentation) -> None:
    presenter, bot = presentation
    await presenter.start(1)
    menu = bot.send_message.await_args.kwargs["reply_markup"].keyboard
    assert len(menu[0]) == 1
    assert menu[0][0].text == "🎁 Тестовый доступ"
    await presenter.copy.repository.update("welcome", RichText("Changed in SQL"), 1)
    await presenter.start(1)
    assert bot.send_message.await_args.args[1] == "Changed in SQL"
    await presenter.simple(1, "demo.profile")
    assert "профиль" in bot.send_message.await_args.args[1]


async def test_old_card_close_removes_controls_when_delete_is_unavailable(presentation) -> None:
    presenter, bot = presentation
    await presenter.close(1, 10)
    bot.delete_message.assert_awaited_once_with(1, 10)
    bot.delete_message.side_effect = TelegramBadRequest(
        method=DeleteMessage(chat_id=1, message_id=10), message="message too old"
    )
    await presenter.close(1, 10)
    assert bot.edit_message_reply_markup.await_args.kwargs["reply_markup"].inline_keyboard == []


async def test_handlers_authorize_each_entry_and_reject_forged_chat(presentation, tmp_path) -> None:
    presenter, bot = presentation
    settings = TelegramSettings(
        token_file=tmp_path / "unused", expected_bot_id=8770568864, administrators=(1,)
    )
    handlers = Handlers(presenter, settings)
    foreign = Message(
        message_id=1,
        date=0,
        chat=Chat(id=2, type="private"),
        from_user=User(id=2, is_bot=False, first_name="Other"),
        text="/start",
    )
    await handlers.start(foreign)
    await handlers.menu(foreign)
    bot.send_message.assert_not_awaited()
    answer = AsyncMock()
    query = SimpleNamespace(
        from_user=User(id=2, is_bot=False, first_name="Other"),
        message=foreign,
        data="demo:catalog",
        answer=answer,
    )
    await handlers.callback(query)
    assert answer.await_count == 1
    forged = SimpleNamespace(
        id="query",
        from_user=User(id=1, is_bot=False, first_name="Admin"),
        chat=Chat(id=2, type="private"),
        data="demo:catalog",
    )
    await handlers.widget(forged)
    bot.send_widget.assert_not_awaited()


async def test_native_handlers_dispatch_and_unknown_actions_are_inert(
    presentation, tmp_path
) -> None:
    presenter, bot = presentation
    settings = TelegramSettings(
        token_file=tmp_path / "unused", expected_bot_id=8770568864, administrators=(1,)
    )
    handlers = Handlers(presenter, settings)
    message = Message(
        message_id=10,
        date=0,
        chat=Chat(id=1, type="private"),
        from_user=User(id=1, is_bot=False, first_name="Admin"),
        text="🛍 Купить подписку",
    )
    await handlers.start(message)
    await handlers.menu(message)
    for action in (
        "menu",
        "catalog",
        "subscription",
        "month",
        "year",
        "text:catalog",
        "links",
        "faq",
        "support",
        "faq:subscription",
        "trial",
        "profile",
        "proxy",
        "admin",
        "unknown",
    ):
        await handlers.action(1, action)
    query = SimpleNamespace(
        from_user=message.from_user, message=message, data="demo:close", answer=AsyncMock()
    )
    await handlers.callback(query)
    bot.delete_message.assert_awaited_once_with(1, 10)
    query.data = "demo:invoice:month"
    await handlers.callback(query)
    await handlers.widget(
        SimpleNamespace(
            id="query", from_user=message.from_user, chat=message.chat, data="demo:invoice:year"
        )
    )
    assert bot.send_widget.await_count >= 5
    routes = router(presenter, settings)
    assert routes.resolve_used_update_types() == ["callback_query", "message", "widget_query"]
