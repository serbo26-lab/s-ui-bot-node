"""Exercise the assembled aiogram routing against real SQL and a local Bot API transport."""

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Message, MessageEntity, Update, User

from sui_bot.config import TelegramSettings
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.editing.models import EditPhase
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.models import EntryDraft
from sui_bot.faq.repository import FaqRepository
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.composition import compose
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.faq.editing.params import DRAFT, MANAGE
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import ScreenPublisher

NOW = datetime.now(UTC)
OWNER = User(id=1, is_bot=False, first_name="Admin")


class LocalSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.counter = 100
        self.markup = None
        self.card_id = None

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        if method.__api_method__ == "editMessageReplyMarkup":
            self.markup, self.card_id = method.reply_markup, method.message_id
        if method.__api_method__ in {"sendMessage", "sendRichMessage"}:
            self.counter += 1
            return Message(
                message_id=self.counter, date=NOW, chat=Chat(id=method.chat_id, type="private")
            )
        return True


class Harness:
    def __init__(self, bot, database, settings, session):
        self.bot, self.database, self.settings, self.session = bot, database, settings, session
        self.dispatcher = compose(bot, database, settings)
        self.edits, self.faq = FaqEdits(database), FaqRepository(database)
        self.updates = 0

    async def feed(self, **payload):
        self.updates += 1
        await self.dispatcher.feed_update(self.bot, Update(update_id=self.updates, **payload))

    async def text(self, value, *, entities=None, actor=OWNER):
        self.session.counter += 1
        await self.feed(
            message=Message(
                message_id=self.session.counter,
                date=NOW,
                chat=Chat(id=actor.id, type="private"),
                from_user=actor,
                text=value,
                entities=entities,
            )
        )

    async def click(self, name, *, data=None, actor=OWNER, message_id=None):
        if data is None:
            data = next(
                button.callback_data
                for row in self.session.markup.inline_keyboard
                for button in row
                if button.callback_data and button.callback_data.endswith(":" + name)
            )
        await self.feed(
            callback_query=CallbackQuery(
                id=str(self.updates + 1),
                from_user=actor,
                chat_instance="test",
                message=Message(
                    message_id=message_id or self.session.card_id,
                    date=NOW,
                    chat=Chat(id=actor.id, type="private"),
                ),
                data=data,
            )
        )

    async def view(self):
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT active_token FROM navigation_messages WHERE actor_id=1 AND message_id=?",
                (self.session.card_id,),
            ) as cursor,
        ):
            token = (await cursor.fetchone())[0]
        return (
            await NavigationRepository(self.database).resolve(
                callback_data(token, "close"),
                1,
                1,
                self.session.card_id,
                now=datetime.now(UTC),
                administrator=True,
            )
        ).view

    async def manage(self):
        await self.text("/admin")
        await self.click("faq")


@pytest.fixture
async def admin(tmp_path):
    database = Database(tmp_path / "admin.sqlite")
    await migrate(database)
    resources = json.loads(
        (Path(__file__).parent.parent / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await ContentRepository(database).seed(
        {key: RichText(item["text"]) for key, item in resources.items()}
    )
    session = LocalSession()
    bot = Bot("8770568864:TEST_ONLY_LOCAL_TRANSPORT", session=session)
    settings = TelegramSettings(
        token_file=tmp_path / "unused", expected_bot_id=8770568864, administrators=(1,)
    )
    yield Harness(bot, database, settings, session)
    await bot.session.close()


async def test_root_edit_preserves_entities_and_only_publishes_after_save(admin):
    await admin.manage()
    card_id = admin.session.card_id
    await admin.click("body")
    assert (await admin.view()).state.route == DRAFT
    text = "🌐 Guide\ncode"
    entities = [
        MessageEntity(type="bold", offset=3, length=5),
        MessageEntity(type="pre", offset=9, length=4, language="python"),
    ]
    await admin.text(text, entities=entities)
    draft = await admin.edits.active(1, now=NOW)
    assert draft.phase == EditPhase.PREVIEW
    expected = RichText(text, (Entity("bold", 3, 5), Entity("pre", 9, 4, {"language": "python"})))
    assert draft.body == expected
    assert (await admin.faq.get(0)).body.text == ""
    assert admin.session.card_id == card_id
    await admin.click("save")
    assert (await admin.faq.get(0)).body == expected
    assert (await admin.view()).state.route == MANAGE
    assert await admin.edits.active(1, now=NOW) is None
    await admin.text("❓ FAQ")
    assert (await admin.view()).state.route == "faq.browse"


async def test_create_page_body_then_nested_link_and_back_to_exact_parent(admin):
    await admin.manage()
    await admin.click("add_page")
    assert "empty" not in (await admin.view()).state.actions
    assert "save" not in (await admin.view()).state.actions
    await admin.text("Android")
    await admin.click("body")
    await admin.text("Install the application")
    await admin.click("save")
    parent = (await admin.faq.page()).children[0]
    assert (await admin.view()).state.params["entry_id"] == parent.id
    await admin.click("add_link")
    await admin.text("Download")
    assert "save" not in (await admin.view()).state.actions
    await admin.click("url")
    await admin.text("https://example.test/download")
    await admin.click("save")
    child = (await admin.faq.page(parent.id)).children[0]
    assert child.url == "https://example.test/download"
    assert (await admin.view()).state.params["entry_id"] == child.id
    assert "body" not in (await admin.view()).state.actions
    assert "add_page" not in (await admin.view()).state.actions
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == parent.id
    await admin.click("back")
    assert (await admin.view()).state.params["entry_id"] == 0


async def test_router_accepts_input_after_restart_but_commands_and_menus_cancel_it(admin):
    await admin.manage()
    await admin.click("body")
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.text("After restart")
    assert (await admin.edits.active(1, now=NOW)).body.text == "After restart"
    await admin.click("body")
    await admin.text("/faq")
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.view()).state.route == "faq.browse"
    await admin.text("🛠 Администратор")
    await admin.click("faq")
    await admin.click("body")
    await admin.text("📱 Мои подписки")
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == ""


async def test_cancel_and_close_never_publish_preview_and_expired_draft_can_close(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("Discarded")
    await admin.click("back")
    assert (await admin.view()).state.route == MANAGE
    assert (await admin.faq.get(0)).body.text == ""
    await admin.click("body")
    async with admin.database.transaction() as connection:
        await connection.execute("UPDATE faq_edit_drafts SET expires_at=created_at+1")
    await admin.click("close")
    assert admin.session.calls[-2].__api_method__ == "deleteMessage"
    assert (await admin.faq.get(0)).body.text == ""


async def test_stale_save_and_other_administrator_edit_do_not_overwrite(admin):
    await admin.manage()
    await admin.click("body")
    await admin.text("My change")
    await admin.faq.set_root(RichText("Other change"), expected_revision=1, now=NOW)
    await admin.click("save")
    assert admin.session.calls[-1].show_alert is True
    assert (await admin.faq.get(0)).body.text == "Other change"
    assert (await admin.edits.active(1, now=NOW)).body.text == "My change"
    await admin.click("back")
    await admin.click("body")
    await admin.click("empty")
    await admin.click("save")
    assert (await admin.faq.get(0)).body.text == ""


async def test_revoked_role_and_foreign_actor_cannot_use_admin_callback(admin):
    await admin.manage()
    view = await admin.view()
    callback = callback_data(view.token, "body")
    outsider = User(id=2, is_bot=False, first_name="Other")
    await admin.click("body", data=callback, actor=outsider)
    assert await admin.edits.active(1, now=NOW) is None
    admin.settings = admin.settings.model_copy(update={"administrators": (2,)})
    admin.dispatcher = compose(admin.bot, admin.database, admin.settings)
    await admin.click("body", data=callback)
    assert await admin.edits.active(1, now=NOW) is None


async def test_management_pagination_renaming_and_back_retains_the_original_page(admin):
    for index in range(12):
        await admin.faq.create(0, EntryDraft(f"Page {index}"), expected_revision=index + 1, now=NOW)
    await admin.manage()
    await admin.click("next")
    assert (await admin.view()).state.params["children_page"] == 1
    selected = (await admin.faq.page(page=1)).children[0]
    await admin.click("open_" + str(selected.id))
    await admin.click("title")
    await admin.text("Renamed")
    await admin.click("save")
    assert (await admin.faq.get(selected.id)).title == "Renamed"
    await admin.click("back")
    assert (await admin.view()).state.params["children_page"] == 1
    await admin.click("previous")
    assert (await admin.view()).state.params["children_page"] == 0


async def test_long_formatted_preview_paginates_without_changing_original_content(admin):
    await admin.manage()
    await admin.click("body")
    value = "x" * 4000
    await admin.text(value, entities=[MessageEntity(type="bold", offset=0, length=4000)])
    await admin.click("next")
    assert (await admin.view()).state.params["text_page"] == 1
    await admin.click("previous")
    await admin.click("save")
    assert (await admin.faq.get(0)).body == RichText(value, (Entity("bold", 0, 4000),))


async def test_old_draft_callbacks_do_not_cancel_a_new_draft_and_invalid_input_is_retained(admin):
    await admin.manage()
    await admin.click("body")
    original = await admin.view()
    old = callback_data(original.token, "close")
    await admin.text("/admin")
    await admin.click("faq")
    await admin.click("add_page")
    current = await admin.edits.active(1, now=NOW)
    await admin.click("close", data=old)
    assert (await admin.edits.active(1, now=NOW)).id == current.id
    await admin.text("\n")
    assert (await admin.edits.active(1, now=NOW)).phase == EditPhase.INPUT
    assert (await admin.faq.page()).total_children == 0


async def test_origin_load_restores_context_but_never_reactivates_superseded_buttons(admin):
    await admin.manage()
    old = await admin.view()
    await admin.click("body")
    nav = NavigationRepository(admin.database)
    origin = await nav.origin(old.token, 1, 1, now=NOW, administrator=True)
    assert origin.state.route == MANAGE
    old_callback = callback_data(old.token, "close")
    with pytest.raises(NavigationUnavailable):
        await nav.resolve(old_callback, 1, 1, origin.message_id, now=NOW, administrator=True)


async def test_navigation_in_another_card_ends_draft_input_without_publishing(admin):
    entry = await admin.faq.create(0, EntryDraft("Article"), expected_revision=1, now=NOW)
    await admin.text("/faq")
    public = await admin.view()
    await admin.manage()
    await admin.click("body")
    await admin.click(
        "open_" + str(entry.id),
        data=callback_data(public.token, "open_" + str(entry.id)),
        message_id=public.message_id,
    )
    assert await admin.edits.active(1, now=NOW) is None
    assert (await admin.faq.get(0)).body.text == ""
    assert (await admin.view()).state.route == "faq.browse"


async def test_route_authorization_does_not_depend_only_on_the_stored_admin_flag(admin):
    navigation = NavigationRepository(admin.database)
    view = await navigation.create(1, 1, ViewState(route="protected"), now=NOW)
    await navigation.bind(view.token, 1, 1, 1000, now=NOW)
    controller = NavigationController(
        ScreenPublisher(admin.bot, navigation),
        ContentRepository(admin.database),
        ActorLocks(),
        lambda actor: True,
        lambda actor: False,
    )
    handler = AsyncMock(return_value=None)
    controller.register("protected", handler, requires_admin=True)
    with pytest.raises(ValueError):
        controller.register("protected", handler)
    query = CallbackQuery(
        id="role",
        from_user=OWNER,
        chat_instance="test",
        data=callback_data(view.token, "close"),
        message=Message(message_id=1000, date=NOW, chat=Chat(id=1, type="private")),
    ).as_(admin.bot)
    await controller.callback(query)
    handler.assert_not_awaited()
    assert admin.session.calls[-1].show_alert is True
    controller.administrator = lambda actor: True
    await controller.callback(query)
    handler.assert_awaited_once()
