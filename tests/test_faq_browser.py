"""Exercise the actual SQL/browser/publisher path and its Telegram failures."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import DeleteMessage, EditMessageText
from aiogram.types import CallbackQuery, Chat, Message, User

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.models import EntryDraft
from sui_bot.faq.repository import FaqRepository
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.content import edit_document
from sui_bot.telegram.faq.controller import FaqController
from sui_bot.telegram.faq.router import MenuLabel, router
from sui_bot.telegram.faq.views import BrowseParams, FaqViews
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher

NOW = datetime.now(UTC)


@pytest.fixture
async def browser(tmp_path: Path):
    database = Database(tmp_path / "browser.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    resources = json.loads(
        (Path(__file__).parent.parent / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await content.seed({key: RichText(value["text"]) for key, value in resources.items()})
    bot = AsyncMock(spec=Bot)
    message = Message(message_id=10, date=NOW, chat=Chat(id=1, type="private"))
    bot.send_message.return_value = message
    bot.send_rich_message.return_value = message
    bot.edit_message_text.return_value = message
    bot.edit_message_reply_markup.return_value = message
    navigation = NavigationRepository(database)
    views = FaqViews(FaqRepository(database), content)
    publisher = ScreenPublisher(bot, navigation)
    allowed = {1}
    locks = ActorLocks()
    controller = FaqController(views, publisher, locks, allowed.__contains__)
    navigation_controller = NavigationController(
        publisher, content, locks, allowed.__contains__, allowed.__contains__
    )
    navigation_controller.register("faq.browse", controller.act)
    return SimpleNamespace(
        bot=bot,
        views=views,
        publisher=publisher,
        controller=controller,
        navigation_controller=navigation_controller,
        allowed=allowed,
        database=database,
    )


async def article(browser, title="Article", *, parent=0, body=None, url=None):
    return await browser.views.faq.create(
        parent,
        EntryDraft(title, body or RichText(""), url=url),
        expected_revision=await browser.views.faq.current_revision(),
        now=NOW,
    )


def query(browser, action, *, actor=1, message=10):
    markup = browser.bot.edit_message_reply_markup.await_args.kwargs["reply_markup"]
    target = next(
        button
        for row in markup.inline_keyboard
        for button in row
        if button.callback_data and button.callback_data.endswith(":" + action)
    )
    return Mock(
        spec=CallbackQuery,
        from_user=User(id=actor, is_bot=False, first_name="Test"),
        message=Message(message_id=message, date=NOW, chat=Chat(id=actor, type="private")),
        data=target.callback_data,
        answer=AsyncMock(),
    )


async def active_view(browser):
    async with (
        browser.database.connect() as connection,
        connection.execute(
            "SELECT active_token FROM navigation_messages WHERE actor_id=1 AND message_id=10"
        ) as cursor,
    ):
        token = (await cursor.fetchone())[0]
    return (
        await browser.publisher.navigation.resolve(callback_data(token, "close"), 1, 1, 10, now=NOW)
    ).view


async def test_empty_faq_uses_sql_copy_without_creating_demo_articles(browser):
    await browser.controller.open(1)
    rich = browser.bot.send_rich_message.await_args.kwargs["rich_message"]
    assert rich.blocks[0].text.text == "❓ Помощь и инструкции"
    assert rich.blocks[1].text == "Разделы пока не добавлены."
    markup = browser.bot.edit_message_reply_markup.await_args.kwargs["reply_markup"]
    assert [button.text for row in markup.inline_keyboard for button in row] == ["Закрыть"]
    assert (await browser.views.faq.page()).total_children == 0
    assert (await active_view(browser)).message_id == 10


async def test_child_and_back_edit_the_same_card_and_replayed_old_buttons_fail(browser):
    entry = await article(browser, body=RichText("Body"))
    await browser.controller.open(1)
    old = query(browser, "open_" + str(entry.id))
    await browser.navigation_controller.callback(old)
    child = await active_view(browser)
    assert child.state.params["entry_id"] == entry.id
    assert browser.bot.send_rich_message.await_count == 1
    assert browser.bot.edit_message_text.await_args.kwargs["message_id"] == 10
    await browser.navigation_controller.callback(old)
    assert old.answer.await_args.kwargs["show_alert"] is True
    back = query(browser, "back")
    await browser.navigation_controller.callback(back)
    assert (await active_view(browser)).state.params["entry_id"] == 0
    assert browser.bot.send_rich_message.await_count == 1


async def test_renamed_or_hidden_targets_are_rechecked_on_click(browser):
    entry = await article(browser)
    await browser.controller.open(1)
    chosen = query(browser, "open_" + str(entry.id))
    await browser.views.faq.update(
        entry.id,
        0,
        EntryDraft("Current title"),
        expected_revision=await browser.views.faq.current_revision(),
        now=NOW,
    )
    await browser.navigation_controller.callback(chosen)
    payload = browser.bot.edit_message_text.await_args.kwargs["rich_message"]
    assert payload.blocks[0].text.text == "Current title"
    await browser.controller.open(1)
    chosen = query(browser, "open_" + str(entry.id))
    await browser.views.faq.update(
        entry.id,
        0,
        EntryDraft("Hidden", enabled=False),
        expected_revision=await browser.views.faq.current_revision(),
        now=NOW,
    )
    before = browser.bot.edit_message_text.await_count
    await browser.navigation_controller.callback(chosen)
    assert chosen.answer.await_args.kwargs["show_alert"] is True
    assert browser.bot.edit_message_text.await_count == before


async def test_back_restores_child_list_page_and_home_returns_to_root(browser):
    for index in range(12):
        await article(browser, f"Child {index}")
    await browser.controller.open(1)
    await browser.navigation_controller.callback(query(browser, "children_next"))
    view = await active_view(browser)
    assert view.state.params["children_page"] == 1
    action = next(key for key in view.state.actions if key.startswith("open_"))
    await browser.navigation_controller.callback(query(browser, action))
    await browser.navigation_controller.callback(query(browser, "back"))
    assert (await active_view(browser)).state.params["children_page"] == 1
    await browser.navigation_controller.callback(query(browser, action))
    await browser.navigation_controller.callback(query(browser, "faq_root"))
    restored = await active_view(browser)
    assert restored.state.params["entry_id"] == 0
    assert restored.state.params["children_page"] == 0


async def test_long_formatted_article_can_be_read_completely_without_new_messages(browser):
    body = RichText("🌐" * 5000, (Entity("italic", 0, 10000),))
    entry = await article(browser, body=body)
    await browser.controller.open(1, entry_id=entry.id)
    seen = [browser.bot.send_message.await_args.args[1]]
    while "text_next" in (await active_view(browser)).state.actions:
        await browser.navigation_controller.callback(query(browser, "text_next"))
        seen.append(browser.bot.edit_message_text.await_args.kwargs["text"])
    assert "".join(seen) == "Article\n\n" + body.text
    assert browser.bot.send_message.await_count == 1
    final = await active_view(browser)
    assert final.state.params["text_page"] == 2
    await browser.navigation_controller.callback(query(browser, "text_previous"))
    assert (await active_view(browser)).state.params["text_page"] == 1


async def test_outdated_text_or_child_pages_are_clamped_after_content_changes(browser):
    entry = await article(browser, body=RichText("short"))
    screen = await browser.views.build(
        BrowseParams(entry_id=entry.id, children_page=100, text_page=100), back=False
    )
    assert screen.state.params["children_page"] == 0
    assert screen.state.params["text_page"] == 0
    assert screen.body.text == "short"


async def test_url_buttons_keep_their_targets_and_do_not_create_navigation_actions(browser):
    entry = await article(browser, url="tg://resolve?domain=example")
    await browser.controller.open(1)
    markup = browser.bot.edit_message_reply_markup.await_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].url == entry.url
    assert markup.inline_keyboard[0][0].callback_data is None
    assert not (await active_view(browser)).state.actions


async def test_foreign_actor_message_and_revoked_access_cannot_use_a_card(browser):
    await browser.controller.open(1)
    for actor, message in ((2, 10), (1, 11)):
        action = query(browser, "close", actor=actor, message=message)
        await browser.navigation_controller.callback(action)
    browser.allowed.clear()
    await browser.navigation_controller.callback(query(browser, "close"))
    browser.bot.delete_message.assert_not_awaited()
    with pytest.raises(NavigationUnavailable):
        await browser.controller.open(1)


async def test_restart_and_external_origin_restore_exact_context(browser):
    nav = browser.publisher.navigation
    origin = await nav.create(
        1, 1, ViewState(route="subscriptions.detail", params={"id": "sub-one", "page": 7}), now=NOW
    )
    await nav.bind(origin.token, 1, 1, 99, now=NOW)
    await browser.controller.open(1, origin=origin)
    restore = AsyncMock()
    reopened = FaqController(
        browser.views,
        browser.publisher,
        ActorLocks(),
        browser.allowed.__contains__,
        restore_origin=restore,
    )
    browser.navigation_controller.destinations.clear()
    browser.navigation_controller.register("faq.browse", reopened.act)
    await browser.navigation_controller.callback(query(browser, "back"))
    args = restore.await_args.args
    assert args[0].state.params == {"id": "sub-one", "page": 7}
    assert args[1] == 10


async def test_missing_external_restorer_and_invalid_params_produce_recoverable_alert(browser):
    nav = browser.publisher.navigation
    origin = await nav.create(1, 1, ViewState(route="subscriptions.detail"), now=NOW)
    await nav.bind(origin.token, 1, 1, 99, now=NOW)
    await browser.controller.open(1, origin=origin)
    back = query(browser, "back")
    await browser.navigation_controller.callback(back)
    assert back.answer.await_args.kwargs["show_alert"] is True
    view = await active_view(browser)
    async with browser.database.transaction() as c:
        payload = view.state.model_dump()
        payload["params"]["entry_id"] = "not an integer"
        await c.execute(
            "UPDATE navigation_views SET state_json=? WHERE token=?",
            (json.dumps(payload), view.token),
        )
    close = query(browser, "close")
    await browser.navigation_controller.callback(close)
    assert close.answer.await_args.kwargs["show_alert"] is True


async def test_close_removes_card_and_old_buttons_cannot_close_it_again(browser):
    await browser.controller.open(1)
    close = query(browser, "close")
    await browser.navigation_controller.callback(close)
    browser.bot.delete_message.assert_awaited_once_with(1, 10)
    await browser.navigation_controller.callback(close)
    assert browser.bot.delete_message.await_count == 1
    assert close.answer.await_args.kwargs["show_alert"] is True


async def test_old_card_deletion_failure_removes_controls(browser):
    browser.bot.delete_message.side_effect = TelegramBadRequest(
        method=DeleteMessage(chat_id=1, message_id=10), message="too old"
    )
    await browser.controller.open(1)
    await browser.navigation_controller.callback(query(browser, "close"))
    assert (
        browser.bot.edit_message_reply_markup.await_args.kwargs["reply_markup"].inline_keyboard
        == []
    )


async def test_menu_filter_and_private_entry_checks_use_current_sql_label(browser):
    user = User(id=1, is_bot=False, first_name="Test")
    message = Message(
        message_id=1, date=NOW, chat=Chat(id=1, type="private"), from_user=user, text="❓ FAQ"
    )
    menu = MenuLabel(browser.controller)
    assert await menu(message)
    await browser.controller.open_message(message)
    assert browser.bot.send_rich_message.await_count == 1
    await browser.views.content.update("menu.faq", RichText("Changed label"), 1)
    assert not await menu(message)
    no_actor = message.model_copy(update={"from_user": None})
    group = message.model_copy(update={"chat": Chat(id=-1, type="group")})
    foreign = message.model_copy(update={"chat": Chat(id=2, type="private")})
    for value in (no_actor, group, foreign):
        await browser.controller.open_message(value)
    assert browser.bot.send_rich_message.await_count == 1
    assert router(browser.controller).resolve_used_update_types() == ["message"]


async def test_unknown_callback_route_is_inert(browser):
    nav = browser.publisher.navigation
    view = await nav.create(1, 1, ViewState(route="other.route"), now=NOW)
    await nav.bind(view.token, 1, 1, 10, now=NOW)
    item = Mock(
        spec=CallbackQuery,
        from_user=User(id=1, is_bot=False, first_name="Test"),
        message=Message(message_id=10, date=NOW, chat=Chat(id=1, type="private")),
        data=callback_data(view.token, "close"),
        answer=AsyncMock(),
    )
    await browser.navigation_controller.callback(item)
    assert item.answer.await_args.kwargs["show_alert"] is True
    browser.bot.delete_message.assert_not_awaited()


async def test_replacement_network_failure_invalidates_old_controls_without_creating_a_second_card(
    browser,
):
    entry = await article(browser)
    await browser.controller.open(1)
    old = query(browser, "open_" + str(entry.id))
    browser.bot.edit_message_text.side_effect = TelegramNetworkError(
        method=EditMessageText(chat_id=1, message_id=10, text="test"), message="unknown outcome"
    )
    with pytest.raises(TelegramNetworkError):
        await browser.navigation_controller.callback(old)
    with pytest.raises(NavigationUnavailable):
        await browser.publisher.navigation.resolve(old.data, 1, 1, 10, now=NOW)
    assert browser.bot.send_rich_message.await_count == 1


async def test_publisher_validates_size_and_controls_before_network_activity(browser):
    state = ViewState(route="faq.browse")
    large = Screen(RichText("Title"), RichText("x" * 4096), state, ())
    invalid = Screen(
        RichText("Title"), RichText("body"), state, ((ScreenButton("Bad", "unknown"),),)
    )
    no_origin = Screen(
        RichText("Title"), RichText("body"), state, ((ScreenButton("Back", "back"),),)
    )
    for screen in (large, invalid, no_origin):
        with pytest.raises(ValueError):
            await browser.publisher.show(1, screen, now=NOW)
    browser.bot.send_message.assert_not_awaited()
    browser.bot.send_rich_message.assert_not_awaited()


async def test_prepared_specialized_context_is_inert_until_its_delivery_is_persisted_and_bound(
    browser,
):
    state = ViewState(route="support.history", actions={"refresh": {}})
    screen = Screen(
        RichText("History"),
        RichText("x" * 6000),
        state,
        ((ScreenButton("Refresh", "refresh"), ScreenButton("Close", "close")),),
    )
    view = await browser.publisher.prepare(1, screen, now=NOW)
    assert view.message_id is None
    markup = browser.publisher.markup(screen, view.token)
    data = markup.inline_keyboard[0][0].callback_data
    assert data == callback_data(view.token, "refresh")
    assert len(data.encode()) <= 64
    with pytest.raises(NavigationUnavailable):
        await browser.publisher.navigation.resolve(data, 1, 1, 10, now=NOW)
    await browser.publisher.navigation.bind(view.token, 1, 1, 10, now=NOW)
    resolved = await browser.publisher.navigation.resolve(data, 1, 1, 10, now=NOW)
    assert resolved.view.state == state
    browser.bot.send_rich_message.assert_not_awaited()
    browser.bot.send_message.assert_not_awaited()
    browser.bot.edit_message_reply_markup.assert_not_awaited()


async def test_prepare_rejects_bad_controls_before_saving_an_inert_context(browser):
    invalid = Screen(
        RichText("History"),
        RichText("Body"),
        ViewState(route="support.history"),
        ((ScreenButton("Unknown", "unknown"),),),
    )
    with pytest.raises(ValueError):
        await browser.publisher.prepare(1, invalid, now=NOW)
    async with (
        browser.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM navigation_views") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


@pytest.mark.parametrize(
    "label,action,url",
    [("", "open", None), ("X", None, None), ("X", "open", "https://example.test")],
)
def test_invalid_screen_buttons_are_rejected(label, action, url):
    with pytest.raises(ValueError):
        ScreenButton(label, action, url)


async def test_actor_serialization_has_no_leak_when_waiters_are_cancelled():
    locks = ActorLocks()
    entered = asyncio.Event()

    async def enter():
        async with locks.hold(1):
            entered.set()

    async with locks.hold(1):
        waiter = asyncio.create_task(enter())
        await asyncio.sleep(0)
        assert not entered.is_set()
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        async with locks.hold(2):
            assert not entered.is_set()
    await enter()
    assert entered.is_set()
    assert not locks._entries


@pytest.mark.parametrize("plain", [True, False])
async def test_edit_document_handles_native_rejection_and_already_updated_text(plain):
    bot = AsyncMock(spec=Bot)
    method = EditMessageText(chat_id=1, message_id=10, text="test")
    message = Message(message_id=10, date=NOW, chat=Chat(id=1, type="private"))
    bot.edit_message_text.side_effect = (
        [TelegramBadRequest(method=method, message="not supported"), message]
        if plain
        else TelegramBadRequest(method=method, message="message is not modified")
    )
    await edit_document(bot, 1, 10, RichText("Title"), RichText("Body"))
    assert bot.edit_message_text.await_count == (2 if plain else 1)


async def test_formatted_edit_preserves_entities_and_does_not_swallow_other_errors():
    bot = AsyncMock(spec=Bot)
    bot.edit_message_text.return_value = Message(
        message_id=10, date=NOW, chat=Chat(id=1, type="private")
    )
    body = RichText("Body", (Entity("bold", 0, 4),))
    await edit_document(bot, 1, 10, RichText("Title"), body)
    assert bot.edit_message_text.await_args.kwargs["text"] == "Title\n\nBody"
    method = EditMessageText(chat_id=1, message_id=10, text="test")
    bot.edit_message_text.side_effect = TelegramBadRequest(
        method=method, message="message is not modified"
    )
    await edit_document(bot, 1, 10, RichText("Title"), body)
    bot.edit_message_text.side_effect = TelegramBadRequest(
        method=method, message="message not found"
    )
    with pytest.raises(TelegramBadRequest):
        await edit_document(bot, 1, 10, RichText("Title"), body)
    blank = RichText("")
    with pytest.raises(ValueError):
        await edit_document(bot, 1, 10, blank, blank)
