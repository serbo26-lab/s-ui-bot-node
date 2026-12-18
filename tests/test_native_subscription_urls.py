"""Published native URL context and owner-scoped reveal/copy, using invented endpoints."""

import json

import httpx
import pytest
from aiogram.types import User

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs, subscription_base
from sui_bot.telegram.screens import ScreenButton
from tests.native_panel_fixtures import envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.telegram_app import Harness
from tests.test_subscription_browser import app as app
from tests.test_subscription_browser import open_card

BASE = "https://sub.example.test/access/"


async def test_existing_load_supplies_final_uri_without_calling_subscription_or_settings(
    native_settings,
):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url.path.endswith("/apiv2/load")
        assert not request.url.params
        return httpx.Response(200, json=envelope({"subURI": BASE, "tls": "ignored secret"}))

    async with NativePanelClient(native_settings, transport=httpx.MockTransport(handle)) as panel:
        assert await panel.subscription_base() == BASE
    assert len(calls) == 1


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        {},
        {"subURI": 1},
        {"subURI": ""},
        {"subURI": "/sub/"},
        {"subURI": "https://sub.example.test/access"},
        {"subURI": "https://user:secret@sub.example.test/access/"},
        {"subURI": "https://sub.example.test/access/?x=1"},
        {"subURI": "https://sub.example.test/access/#fragment"},
        {"subURI": "https://sub.example.test:0/access/"},
        {"subURI": "https://sub.example.test:invalid/access/"},
        {"subURI": "https://sub.example.test/line\nbreak/"},
        {"subURI": "https://sub.example.test/line\x7fbreak/"},
        {"subURI": "https://sub.example.test\\unexpected/access/"},
        {"subURI": "file:///private/"},
        {"subURI": "https://sub.example.test/" + "x" * 2048 + "/"},
    ],
)
def test_missing_or_unaddressable_base_never_becomes_a_guessed_link(value):
    with pytest.raises(PanelError) as caught:
        subscription_base(value)
    assert "secret" not in str(caught.value)


def test_exact_name_is_one_encoded_native_segment_and_formats_are_explicit():
    urls = SubscriptionURLs.from_native(BASE, "Name !?#+%👩‍💻")
    assert urls.happ == BASE + "Name%20%21%3F%23%2B%25%F0%9F%91%A9%E2%80%8D%F0%9F%92%BB?format=happ"
    assert urls.clash == urls.happ.removesuffix("happ") + "clash"
    assert BASE not in repr(urls)
    assert subscription_base({"subURI": "http://sub.example.test:2080/access/"}).startswith("http:")


@pytest.mark.parametrize("name", ["", ".", "..", "not/a/single-segment"])
def test_native_route_limit_is_explicit_instead_of_changing_an_existing_name(name):
    with pytest.raises(PanelError, match="subscription_url_unavailable"):
        SubscriptionURLs.from_native(BASE, name)


async def test_copy_is_independent_of_reveal_and_both_formats_toggle_separately(app):
    bot, _, _ = app
    await open_card(bot)
    identifier = bot.session.card_id
    assert BASE not in bot.card_text()
    assert "ссылка скрыта" in bot.card_text()
    view = await bot.view()
    markup = next(
        method.reply_markup
        for method in reversed(bot.session.calls)
        if getattr(method, "reply_markup", None) is not None
        and hasattr(method.reply_markup, "inline_keyboard")
    )
    copies = [
        button.copy_text.text
        for row in markup.inline_keyboard
        for button in row
        if button.copy_text is not None
    ]
    assert copies == [
        BASE + "Exact%20name%2010?format=happ",
        BASE + "Exact%20name%2010?format=clash",
    ]
    assert BASE not in json.dumps(view.state.params)
    assert BASE not in json.dumps(view.state.actions)
    await bot.click("happ")
    assert copies[0] in bot.card_text()
    assert copies[1] not in bot.card_text()
    await bot.click("clash")
    assert copies[0] in bot.card_text()
    assert copies[1] in bot.card_text()
    await bot.click("happ")
    assert copies[0] not in bot.card_text()
    assert copies[1] in bot.card_text()
    assert bot.session.card_id == identifier


async def test_arrows_hide_both_reveals_and_never_reuse_previous_subscription_links(app):
    bot, _, _ = app
    await open_card(bot)
    await bot.click("happ")
    await bot.click("clash")
    await bot.click("next")
    assert BASE not in bot.card_text()
    view = await bot.view()
    assert not view.state.params["show_happ"]
    assert not view.state.params["show_clash"]
    await bot.click("clash")
    assert "Exact%20name%2011?format=clash" in bot.card_text()
    assert "Exact%20name%2010" not in bot.card_text()


async def test_current_owner_change_during_url_read_cannot_publish_copy_or_plain_url(app):
    bot, server, _ = app

    def owner_changed():
        server.cards[10]["desc"] = "TGID=200 PLAN=sample"

    server.on_base = owner_changed
    await open_card(bot)
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert BASE not in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh"}


async def test_restart_reveal_refresh_uses_current_native_name_and_context(app):
    bot, server, panel = app
    await open_card(bot)
    await bot.click("clash")
    restored = Harness(bot.bot, bot.database, bot.settings, bot.session, panel=panel)
    restored.updates = bot.updates
    server.cards[10]["name"] = "Renamed current native name"
    await restored.click("refresh")
    assert "Renamed%20current%20native%20name?format=clash" in restored.card_text()
    assert "Exact%20name%2010" not in restored.card_text()
    assert (await restored.view()).state.params["show_clash"]


async def test_url_failure_never_offers_a_cached_copy_and_retry_recovers(app):
    bot, server, _ = app
    await open_card(bot)
    await bot.click("happ")
    server.failed = True
    await bot.click("refresh")
    assert BASE not in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh"}
    server.failed = False
    await bot.click("refresh")
    assert "Exact%20name%2010?format=happ" in bot.card_text()


async def test_long_link_is_never_truncated_or_put_into_an_unsupported_copy_button(app):
    bot, server, _ = app
    server.cards[10]["name"] = "long-name-" + "x" * 260
    await open_card(bot)
    assert "Для длинной ссылки" in bot.card_text()
    markup = next(
        method.reply_markup
        for method in reversed(bot.session.calls)
        if getattr(method, "reply_markup", None) is not None
        and hasattr(method.reply_markup, "inline_keyboard")
    )
    assert all(button.copy_text is None for row in markup.inline_keyboard for button in row)
    await bot.click("happ")
    assert BASE + server.cards[10]["name"] + "?format=happ" in bot.card_text()


async def test_foreign_actor_cannot_reveal_or_refresh_another_actors_card(app):
    bot, server, _ = app
    await open_card(bot)
    calls = len(server.calls)
    await bot.click("happ", actor=User(id=2, is_bot=False, first_name="Foreign"))
    assert len(server.calls) == calls
    assert BASE not in bot.card_text()


def test_shared_native_copy_primitive_has_exact_utf16_limit_and_one_target():
    button = ScreenButton("Copy", copy_text="👩" * 128)
    assert button.copy_text is not None
    for options in (
        {"copy_text": ""},
        {"copy_text": "👩" * 129},
        {"copy_text": "text", "action": "forbidden"},
    ):
        with pytest.raises(ValueError):
            ScreenButton("Copy", **options)
    assert button.action is None


@pytest.mark.parametrize(
    "reply", [httpx.Response(503), httpx.Response(200, json=envelope({"subURI": ""}))]
)
async def test_url_context_failure_keeps_access_facts_without_guessing_a_copy(app, reply):
    bot, server, _ = app
    server.on_base = lambda: reply
    await open_card(bot)
    assert "Exact name 10" in bot.card_text()
    assert "Ссылки подключения пока недоступны" in bot.card_text()
    assert "happ" not in (await bot.view()).state.actions
    assert BASE not in bot.card_text()
