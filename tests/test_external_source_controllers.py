"""Component composition uses real SQL and synthetic Telegram/native HTTP transports."""

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Chat, Message, Update, User

from sui_bot.config import TelegramSettings
from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.external_sources import form_store
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.prototype.external_sources import compose_sources
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.telegram.catalog.params import SALES
from sui_bot.telegram.external_sources.params import DETAIL, DIRECTORY, FORM
from sui_bot.telegram.locks import ActorLocks
from sui_bot.telegram.navigation import NavigationController
from sui_bot.telegram.screens import Screen, ScreenButton, ScreenPublisher
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import LocalSession, rich_text
from tests.test_external_source_input import VLESS

ACTOR = User(id=1, first_name="Example admin", is_bot=False)
URL = "http://127.0.0.1:18080/example.txt"


class App:
    def __init__(self, feature, navigation, publisher, inputs, session, database):
        self.feature, self.navigation, self.publisher = feature, navigation, publisher
        self.inputs, self.session, self.database = inputs, session, database
        self.update_id, self.card_id = 0, None

    async def current(self):
        async with (
            self.database.connect() as connection,
            connection.execute(
                "SELECT active_token FROM navigation_messages WHERE actor_id=1 AND message_id=?",
                (self.card_id,),
            ) as cursor,
        ):
            token = (await cursor.fetchone())[0]
        return await self.publisher.navigation.origin(
            token, 1, 1, now=datetime.now(UTC), administrator=True
        )

    async def click(self, name):
        data = next(
            button.callback_data
            for row in self.session.markup.inline_keyboard
            for button in row
            if button.callback_data and button.callback_data.endswith(":" + name)
        )
        self.update_id += 1
        query = CallbackQuery(
            id=f"query-{self.update_id}",
            from_user=ACTOR,
            chat_instance="example-chat",
            data=data,
            message=Message(
                message_id=self.card_id, date=datetime.now(UTC), chat=Chat(id=1, type="private")
            ),
        ).as_(self.publisher.bot)
        await self.navigation.callback(
            query, Update(update_id=self.update_id, callback_query=query)
        )

    async def text(self, value):
        self.update_id += 1
        message = Message(
            message_id=500 + self.update_id,
            date=datetime.now(UTC),
            from_user=ACTOR,
            chat=Chat(id=1, type="private"),
            text=value,
        ).as_(self.publisher.bot)
        await self.feature.forms.input.capture(
            message,
            await self.inputs.current(1, now=datetime.now(UTC)),
            Update(update_id=self.update_id, message=message),
        )


@pytest.fixture
async def app(tmp_path, native_settings):
    database = Database(tmp_path / "source-ui.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    resource = json.loads(
        (Path(__file__).parents[1] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await content.seed({key: RichText(item["text"]) for key, item in resource.items()})
    session = LocalSession()
    bot = Bot("123456789:TEST_ONLY_LOCAL_TRANSPORT", session=session)
    settings = TelegramSettings(
        token_file=tmp_path / "unused", expected_bot_id=123456789, administrators=(1,)
    )
    publisher = ScreenPublisher(bot, NavigationRepository(database))
    inputs, locks = InputCoordinator(database), ActorLocks()
    inputs.register(form_store.FEATURE, form_store.cancel_context)
    probe = SimpleNamespace(calls=[], manual_offset=None)

    def native(request):
        probe.calls.append(request)
        if probe.manual_offset is not None:
            assert session.calls[probe.manual_offset].__api_method__ == "answerCallbackQuery"
        if request.url.path.endswith("/clients"):
            return httpx.Response(200, json=envelope({"clients": []}))
        assert request.url.path.endswith("/subConvert")
        return httpx.Response(
            200, json=envelope([{"type": "vless", "uuid": "synthetic-private-key"}])
        )

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(native)) as panel:

        async def sales():
            return Screen(
                await content.get("admin.sales"),
                await content.get("catalog.sales.body"),
                ViewState(route=SALES, actions={"sources": {}}),
                ((ScreenButton((await content.get("admin.sources")).text, "sources"),),),
            )

        async def restore_parent(view, message_id):
            assert view.state.route == SALES
            await publisher.show(
                1,
                await sales(),
                now=datetime.now(UTC),
                message_id=message_id,
                requires_admin=True,
                administrator=True,
            )

        feature = compose_sources(
            database,
            publisher,
            settings,
            locks,
            inputs,
            panel,
            restore_parent,
            SourceTrust(native_feeds=(URL,)),
        )
        navigation = NavigationController(
            publisher, content, locks, settings.is_allowed_test_actor, settings.is_administrator
        )
        feature.register(navigation)

        async def entry(action, data, message_id):
            await feature.admin.from_sales(action, message_id)
            return None

        navigation.register(SALES, entry, requires_admin=True)
        result = App(feature, navigation, publisher, inputs, session, database)
        view = await publisher.show(
            1, await sales(), now=datetime.now(UTC), requires_admin=True, administrator=True
        )
        result.card_id = view.message_id
        try:
            yield result, probe
        finally:
            await bot.session.close()


async def test_component_add_rename_cancel_delete_and_sales_return_share_one_card(app):
    app, _ = app
    await app.click("sources")
    assert (await app.current()).state.route == DIRECTORY
    await app.click("add")
    await app.click("links")
    await app.text("Example source")
    await app.text(VLESS)
    assert (await app.current()).state.route == FORM
    assert not (await SourceCatalog(app.database).read()).sources
    await app.click("save")
    current = await app.current()
    assert current.state.route == DETAIL
    identifier = current.state.params["identifier"]
    await app.click("name")
    await app.text("Changed")
    await app.click("save")
    assert (await SourceCatalog(app.database).get(identifier)).value.name == "Changed"
    await app.click("assignment")
    await app.click("trial")
    await app.click("back")
    assert (await app.current()).state.route == DETAIL
    assert not (await SourceCatalog(app.database).get(identifier)).value.assignment.trial
    await app.click("remove")
    await app.click("save")
    assert (await app.current()).state.route == DIRECTORY
    assert not (await SourceCatalog(app.database).read()).sources
    await app.click("back")
    assert (await app.current()).state.route == SALES


async def test_native_url_is_checked_on_panel_and_manual_check_acks_before_http(app):
    app, probe = app
    await app.click("sources")
    await app.click("add")
    await app.click("sub")
    await app.text("Example subscription")
    await app.text(URL)
    await app.click("save")
    identifier = (await app.current()).state.params["identifier"]
    before = await SourceCatalog(app.database).get(identifier)
    assert [row.uri for row in before.value.links] == [URL]
    assert before.check_ok
    assert len(probe.calls) == 1
    probe.manual_offset = len(app.session.calls)
    await app.click("check")
    after = await SourceCatalog(app.database).get(identifier)
    assert after.check_ok
    assert after.value == before.value
    assert len(probe.calls) == 2
    assert (await app.current()).state.route == DETAIL
    assert (await app.feature.refresh()).attempted == ()
    assert len(probe.calls) == 2


async def test_assignment_review_acknowledges_before_native_population_read_and_shows_progress(app):
    app, probe = app
    await app.click("sources")
    await app.click("add")
    await app.click("links")
    await app.text("Example source")
    await app.text(VLESS)
    await app.click("save")
    await app.click("assignment")
    await app.click("trial")
    probe.manual_offset = len(app.session.calls)
    await app.click("review")
    assert probe.calls[-1].url.path.endswith("/clients")
    assert "save" in (await app.current()).state.actions
    assert any(
        "Считаю охват"
        in (
            "\n".join(
                rich_text(block.text)
                for block in call.rich_message.blocks
                if hasattr(block, "text")
            )
            if getattr(call, "rich_message", None) is not None
            else (getattr(call, "text", "") or "")
        )
        for call in app.session.calls[probe.manual_offset :]
    )


async def test_unapproved_feed_cannot_reach_the_native_resolver(app):
    app, probe = app
    await app.click("sources")
    await app.click("add")
    await app.click("sub")
    await app.text("Example source")
    await app.text(URL + "?different")
    assert not probe.calls
    assert not (await SourceCatalog(app.database).read()).sources


async def test_each_local_resolver_has_its_own_exact_destinations(monkeypatch):
    from unittest.mock import AsyncMock

    from sui_bot.external_sources.fetch import SourceFetchError

    other = URL + "?different"
    trust = SourceTrust(local_downloads=(URL,), native_feeds=(other,))
    assert URL not in repr(trust)
    download = AsyncMock(return_value=b"synthetic")
    native = AsyncMock(return_value=2)
    monkeypatch.setattr("sui_bot.external_sources.trust.fetch", download)
    for url in (other, URL + "/extra", URL.replace("http", "HTTP")):
        with pytest.raises(SourceFetchError):
            await trust.download(url)
    validate = trust.validator(native)
    with pytest.raises(SourceFetchError):
        await validate(URL)
    download.assert_not_called()
    native.assert_not_called()
    assert await trust.download(URL) == b"synthetic"
    assert await validate(other) == 2
