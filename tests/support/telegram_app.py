"""The actual test application with real SQL and a local, deterministic Telegram transport."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.types import BotFullInfo, CallbackQuery, Chat, Message, Update, User

from sui_bot.config import TelegramSettings
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.models import EntryDraft
from sui_bot.faq.repository import FaqRepository
from sui_bot.monitoring.tracking import initialize as initialize_monitoring
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.composition import compose
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate

NOW = datetime.now(UTC)
OWNER = User(id=1, is_bot=False, first_name="Admin")


class LocalSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.calls = []
        self.counter = 100
        self.markup = None
        self.card_id = None
        self.markups = {}
        self.contents = {}

    def focus(self, message_id):
        self.card_id, self.markup = message_id, self.markups[message_id]

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):
        yield b""

    async def make_request(self, bot, method, timeout=None):
        self.calls.append(method)
        name = method.__api_method__
        if name == "getMe":
            return BotFullInfo(
                id=123456789,
                is_bot=True,
                first_name="Example Bot",
                can_join_groups=False,
                can_read_all_group_messages=False,
                supports_guest_queries=False,
                supports_inline_queries=False,
                needs_inline_query_location=False,
                can_connect_to_business=False,
                has_main_web_app=False,
                has_topics_enabled=False,
                allows_users_to_create_topics=False,
                has_topic_sidebar=False,
                can_manage_bots=False,
                supports_join_request_queries=False,
            )
        if name == "editMessageReplyMarkup":
            self.markup, self.card_id = method.reply_markup, method.message_id
            self.markups[method.message_id] = method.reply_markup
        if name.startswith("editMessage"):
            if name == "editMessageText":
                self.contents[method.message_id] = method
            return Message(
                message_id=method.message_id, date=NOW, chat=Chat(id=method.chat_id, type="private")
            )
        if name.startswith("send"):
            self.counter += 1
            if name in {"sendMessage", "sendRichMessage"}:
                self.contents[self.counter] = method
            return Message(
                message_id=self.counter, date=NOW, chat=Chat(id=method.chat_id, type="private")
            )
        return True


def next_message_date():
    """A synthetic message typed in the first full second after the last callback.

    Telegram rounds its wire format to seconds. Boundary and pre-acknowledgment
    updates use explicit timestamps in the dedicated support tests.
    """
    return datetime.now(UTC).replace(microsecond=0) + timedelta(seconds=1)


class Harness:
    def __init__(self, bot, database, settings, session, *, panel=None, public_contacts=None):
        self.bot, self.database, self.settings, self.session = bot, database, settings, session
        self.dispatcher = compose(
            bot, database, settings, panel=panel, public_contacts=public_contacts
        )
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
                date=next_message_date(),
                chat=Chat(id=actor.id, type="private"),
                from_user=actor,
                text=value,
                entities=entities,
            )
        )

    async def click(self, name, *, data=None, actor=OWNER, message_id=None):
        if data is None:
            data = self.button_data(name)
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

    def button_data(self, name):
        return next(
            button.callback_data
            for row in self.session.markup.inline_keyboard
            for button in row
            if button.callback_data and button.callback_data.endswith(":" + name)
        )

    def card_text(self, *, focused=False):
        method = self.session.contents.get(self.session.card_id) if focused else None
        if method is None:
            method = next(
                call
                for call in reversed(self.session.calls)
                if call.__api_method__ in {"sendMessage", "sendRichMessage", "editMessageText"}
            )
        rich = getattr(method, "rich_message", None)
        if rich is not None:
            return "\n".join(rich_text(block) for block in rich.blocks)
        return method.text

    async def article(self, title, *, parent=0, **kwargs):
        return await self.faq.create(
            parent,
            EntryDraft(title, **kwargs),
            expected_revision=await self.faq.current_revision(),
            now=NOW,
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
        await self.click("interface")
        await self.click("faq")


def rich_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(rich_text(item) for item in value)
    if hasattr(value, "blocks"):
        return "\n".join(rich_text(block) for block in value.blocks)
    return rich_text(getattr(value, "text", ""))


async def create_harness(tmp_path: Path, *, panel=None, test_users=()) -> Harness:
    database = Database(tmp_path / "admin.sqlite")
    await migrate(database)
    await initialize_monitoring(database, now=datetime.now(UTC))
    resources = json.loads(
        (Path(__file__).parents[2] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await ContentRepository(database).seed(
        {
            key: RichText(
                item["text"], tuple(Entity.from_dict(value) for value in item.get("entities", []))
            )
            for key, item in resources.items()
        }
    )
    session = LocalSession()
    bot = Bot("123456789:TEST_ONLY_LOCAL_TRANSPORT", session=session)
    settings = TelegramSettings(
        token_file=tmp_path / "unused",
        expected_bot_id=123456789,
        administrators=(1,),
        test_users=test_users,
    )
    return Harness(bot, database, settings, session, panel=panel)
