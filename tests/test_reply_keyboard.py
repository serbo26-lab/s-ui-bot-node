"""Only consumed root captions in private chats can be discarded."""

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteMessage

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from tests.support.telegram_app import create_harness


@pytest.fixture
async def menu_app(tmp_path):
    app = await create_harness(tmp_path)
    try:
        yield app
    finally:
        await app.bot.session.close()


async def test_reply_buttons_remove_the_incoming_message_only(menu_app):
    app = menu_app
    store = ContentRepository(app.database)
    await store.update("menu.support", RichText("Help desk"), 1)
    await app.text("/start")
    await app.text("A regular message")
    await app.text("/profile")
    assert not any(isinstance(c, DeleteMessage) for c in app.session.calls)
    expected = []
    for key in (
        "support",
        "admin",
        "proxy",
        "profile",
        "subscriptions",
        "catalog",
        "faq",
        "information",
        "trial",
    ):
        expected.append(app.session.counter + 1)
        await app.text((await store.get("menu." + key)).text)
        deleted = [c.message_id for c in app.session.calls if isinstance(c, DeleteMessage)]
        assert deleted == expected, key
        assert app.session.card_id not in deleted


@pytest.mark.parametrize("timeout", [True, False])
async def test_menu_delete_failure_preserves_working_card(menu_app, monkeypatch, timeout):
    original = menu_app.session.make_request
    attempts = []

    async def reject(bot, method, **kwargs):
        if isinstance(method, DeleteMessage):
            attempts.append(method)
            if timeout:
                raise TimeoutError
            raise TelegramBadRequest(method=method, message="message can't be deleted")
        return await original(bot, method, **kwargs)

    monkeypatch.setattr(menu_app.session, "make_request", reject)
    await menu_app.text("💬 Поддержка")
    assert len(attempts) == 1
    assert (await menu_app.view()).state.route == "support.directory"
    await menu_app.click("filter_all")
    assert len(attempts) == 1
