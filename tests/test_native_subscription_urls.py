"""Published native URL context and owner-scoped reveal/copy, using invented endpoints."""

import json

import httpx
import pytest
from aiogram.types import User

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.integrations.panel.native.subscriptions import (
    ShadowrocketLinks,
    SubscriptionContext,
    SubscriptionURLs,
    subscription_base,
)
from sui_bot.telegram.screens import ScreenButton
from sui_bot.telegram.subscriptions.params import SubscriptionParams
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
        assert (await panel.subscription_context()).base == BASE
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


async def test_connection_has_two_independent_native_copy_buttons_and_masked_urls(app):
    bot, _, _ = app
    await open_card(bot)
    identifier = bot.session.card_id
    assert "connect" not in (await bot.view()).state.actions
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
        BASE + "Exact%20name%2010?format=clash",
        BASE + "Exact%20name%2010?format=happ",
    ]
    assert BASE not in json.dumps(view.state.params)
    assert BASE not in json.dumps(view.state.actions)
    assert all(url in bot.card_text() for url in copies)
    for name, url in zip(("Clash Mi", "Happ"), copies, strict=True):
        assert f"\n{name}\n{url}" in bot.card_text()
        launch, copy = next(
            row for row in markup.inline_keyboard if row[0].text == f"Добавить в {name}"
        )
        assert launch.url == url.replace("?format=", "?format=import-")
        assert copy.text == "Скопировать"
        assert copy.copy_text is not None
        assert copy.copy_text.text == url
    method = bot.session.contents[identifier]
    rich = method.rich_message
    assert rich.skip_entity_detection
    details = rich.blocks[-1]
    assert details.type == "details"
    assert details.summary == "Ссылки для подключения"
    assert BASE not in str(rich.blocks[:-1])
    spans = [item for item in details.blocks[0].text if getattr(item, "type", None) == "code"]
    assert [item.text for item in spans] == copies
    assert '"type":"spoiler"' not in rich.model_dump_json()
    await bot.click("refresh")
    assert BASE in bot.card_text()
    assert bot.session.card_id == identifier


def test_previous_subscription_views_load_without_republishing_reveal_flags():
    state = SubscriptionParams.model_validate(
        {"client_id": 10, "show_happ": True, "show_clash": True}
    )
    assert state.model_dump() == SubscriptionParams(client_id=10).model_dump()
    assert "show_happ" not in state.model_dump()
    assert "show_clash" not in state.model_dump()


async def test_arrows_never_reuse_previous_subscription_links(app):
    bot, _, _ = app
    await open_card(bot)
    await bot.click("next")
    assert BASE in bot.card_text()
    view = await bot.view()
    assert "connection" not in view.state.params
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


async def test_restart_reopen_links_uses_current_native_name_and_context(app):
    bot, server, panel = app
    await open_card(bot)
    restored = Harness(bot.bot, bot.database, bot.settings, bot.session, panel=panel)
    restored.updates = bot.updates
    server.cards[10]["name"] = "Renamed current native name"
    assert "refresh" in (await restored.view()).state.actions
    await restored.click("refresh")
    assert "Renamed%20current%20native%20name?format=clash" in restored.card_text()
    assert "Exact%20name%2010" not in restored.card_text()
    assert "connection" not in (await restored.view()).state.params


async def test_url_failure_never_offers_a_cached_copy_and_retry_recovers(app):
    bot, server, _ = app
    await open_card(bot)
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
    assert BASE + server.cards[10]["name"] + "?format=happ" in bot.card_text()


async def test_foreign_actor_cannot_reveal_or_refresh_another_actors_card(app):
    bot, server, _ = app
    await open_card(bot)
    calls = len(server.calls)
    await bot.click("next", actor=User(id=2, is_bot=False, first_name="Foreign"))
    assert len(server.calls) == calls
    assert "Exact%20name%2011" not in bot.card_text()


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
    assert "connect" not in (await bot.view()).state.actions
    assert BASE not in bot.card_text()


async def test_two_large_addresses_are_never_cut_between_pages(app):
    bot, server, _ = app
    name = "a" * 1650
    server.cards[10]["name"] = name
    await open_card(bot)
    assert BASE + name + "?format=clash" in bot.card_text()
    assert bot.card_text().count(BASE) == 1
    await bot.click("text_next")
    assert BASE + name + "?format=happ" in bot.card_text()
    assert bot.card_text().count(BASE) == 1


async def test_address_larger_than_one_page_is_not_published_as_a_fragment(app):
    bot, server, _ = app
    server.cards[10]["name"] = "a" * 3010
    await open_card(bot)
    assert "Адрес слишком длинный" in bot.card_text()
    assert BASE not in bot.card_text()


def test_import_pages_only_for_supported_native_https_urls():
    formats = frozenset({"clash", "happ"})
    assert (
        SubscriptionURLs.from_native("http://example.test/", "one", formats).import_page("happ")
        is None
    )
    assert SubscriptionURLs.from_native(BASE, "one").import_page("other") is None
    assert SubscriptionURLs.from_native(BASE, "a" * 2048, formats).import_page("clash") is None


async def test_disabled_copy_stays_available_without_import(app):
    bot, server, _ = app
    server.cards[10]["enable"] = False
    await open_card(bot)
    buttons = [b for row in bot.session.markup.inline_keyboard for b in row]
    assert not any(b.url for b in buttons)
    assert sum(bool(b.copy_text) for b in buttons) == 2


@pytest.mark.parametrize(
    ("extra", "kinds"),
    [
        ({}, []),
        ({"subImportFormats": []}, []),
        ({"subImportFormats": "clash"}, []),
        ({"subImportFormats": ["happ", False]}, []),
        ({"subImportFormats": ["happ", "future"]}, ["happ"]),
        ({"subImportFormats": ["clash"]}, ["clash"]),
    ],
)
async def test_import_controls_follow_current_panel_capabilities(app, extra, kinds):
    bot, server, _ = app
    await open_card(bot)
    server.on_base = lambda: httpx.Response(200, json=envelope({"subURI": BASE, **extra}))
    await bot.click("refresh")
    buttons = [b for row in bot.session.markup.inline_keyboard for b in row]
    assert [b.url for b in buttons if b.url] == [
        BASE + "Exact%20name%2010?format=import-" + kind for kind in kinds
    ]
    assert [b.copy_text.text for b in buttons if b.copy_text] == [
        BASE + "Exact%20name%2010?format=" + kind for kind in ("clash", "happ")
    ]


async def test_quota_boundary_blocks_import_until_capacity_returns(app):
    bot, server, _ = app
    card = server.cards[10]
    card.update(volume=100, up=40, down=59)
    await open_card(bot)
    initial = [b.url for row in bot.session.markup.inline_keyboard for b in row if b.url]
    assert len(initial) == 2
    for used in (60, 61):
        card["down"] = used
        await bot.click("refresh")
        assert "🟠 Трафик исчерпан" in bot.card_text()
        assert "🟢 Активна" not in bot.card_text()
        buttons = [b for row in bot.session.markup.inline_keyboard for b in row]
        assert not any(b.url for b in buttons)
        assert sum(bool(b.copy_text) for b in buttons) == 2
    card["volume"] = 102
    await bot.click("refresh")
    assert "🟢 Активна" in bot.card_text()
    assert [b.url for row in bot.session.markup.inline_keyboard for b in row if b.url] == initial
    assert all(call.method == "GET" for call in server.calls)


async def test_format_policy_hides_every_control_and_requires_panel_support(app):
    from sui_bot.features.models import Feature
    from sui_bot.features.repository import FeatureRepository

    bot, server, _ = app
    policy = FeatureRepository(bot.database)

    async def toggle(feature, enabled):
        current = await policy.get()
        await policy.configure(feature, enabled, expected_revision=current.revision)

    def controls():
        buttons = [b for row in bot.session.markup.inline_keyboard for b in row]
        return [b.url for b in buttons if b.url], [b.copy_text.text for b in buttons if b.copy_text]

    await toggle(Feature.SUB_HAPP, False)
    await toggle(Feature.SUB_SHADOWROCKET, True)
    await open_card(bot)
    assert "Happ" not in bot.card_text()
    assert "Shadowrocket" not in bot.card_text()
    assert all("happ" not in value for group in controls() for value in group)

    server.on_base = lambda: httpx.Response(
        200,
        json=envelope(
            {
                "subURI": BASE,
                "subDeliveryFormats": ["plain", "happ", "clash", "json", "shadowrocket"],
                "subImportFormats": ["happ", "clash", "shadowrocket"],
            }
        ),
    )
    root = BASE + "Exact%20name%2010"
    signed = BASE + "10.synthetic-signature/shadowrocket.conf"
    # A legacy panel that advertises the format but lacks the endpoint
    # must not cause the bot to invent a secret URL.
    await bot.click("refresh")
    assert "Shadowrocket" not in bot.card_text()
    assert all("shadowrocket" not in value for group in controls() for value in group)

    server.on_shadowrocket = lambda identifier: httpx.Response(
        200,
        json=envelope(
            {
                "servers": root + "?format=shadowrocket",
                "rules": signed,
                "install": root + "/shadowrocket/install",
            }
        ),
    )
    await bot.click("refresh")
    launches, copies = controls()
    assert root + "/shadowrocket/install" in launches
    assert root + "?format=shadowrocket" in copies
    assert signed in copies
    assert root + "/shadowrocket.conf" not in copies
    assert root + "?format=json" not in copies
    assert "Happ" not in bot.card_text()

    # Import and publication are separate. Missing rules must not remove YAML.
    server.on_base = lambda: httpx.Response(
        200,
        json=envelope(
            {
                "subURI": BASE,
                "subDeliveryFormats": ["plain", "happ", "clash", "json", "shadowrocket"],
                "subImportFormats": [],
            }
        ),
    )
    server.on_shadowrocket = lambda identifier: httpx.Response(
        200, json=envelope({"servers": root + "?format=shadowrocket"})
    )
    await bot.click("refresh")
    launches, copies = controls()
    assert not launches
    assert root + "?format=shadowrocket" in copies
    assert signed not in copies
    assert root + "?format=clash" in copies

    await toggle(Feature.SUB_JSON, True)
    await bot.click("refresh")
    assert root + "?format=json" in controls()[1]

    for feature in (Feature.SUB_CLASH, Feature.SUB_SHADOWROCKET, Feature.SUB_JSON):
        await toggle(feature, False)
    await bot.click("refresh")
    assert controls() == ([], [])
    assert BASE not in bot.card_text()


@pytest.mark.parametrize(
    "value",
    [
        {"servers": "https://sub.example.test/access/Other?format=shadowrocket"},
        {
            "servers": BASE + "one?format=shadowrocket",
            "rules": "https://other.test/x/shadowrocket.conf",
        },
        {
            "servers": BASE + "one?format=shadowrocket",
            "rules": BASE + "one/shadowrocket.conf?bad=1",
        },
        {
            "servers": BASE + "one?format=shadowrocket",
            "install": BASE + "other/shadowrocket/install",
        },
        {"servers": "https://secret@sub.example.test/access/one?format=shadowrocket"},
    ],
)
def test_shadowrocket_links_reject_wrong_client_or_invalid_addresses(value):
    with pytest.raises(PanelError):
        ShadowrocketLinks.from_response(value, "one")


def test_shadowrocket_availability_does_not_override_explicit_delivery_formats():
    context = SubscriptionContext.from_load(
        {
            "subURI": BASE,
            "subDeliveryFormats": ["clash", "happ"],
            "subImportFormats": ["clash", "shadowrocket"],
        }
    )
    assert "shadowrocket" not in context.delivery_formats
    assert ShadowrocketLinks.from_response({"problem": "disabled"}, "one") is None


async def test_shadowrocket_signed_links_never_survive_owner_change_during_lookup(app):
    bot, server, _ = app
    from sui_bot.features.models import Feature
    from sui_bot.features.repository import FeatureRepository

    policy = FeatureRepository(bot.database)
    current = await policy.get()
    await policy.configure(Feature.SUB_SHADOWROCKET, True, expected_revision=current.revision)
    server.on_base = lambda: httpx.Response(
        200,
        json=envelope(
            {
                "subURI": BASE,
                "subDeliveryFormats": ["clash", "happ", "shadowrocket"],
                "subImportFormats": ["clash", "happ", "shadowrocket"],
            }
        ),
    )

    def owner_changed(identifier):
        server.cards[identifier]["desc"] = "TGID=200 PLAN=sample"
        return httpx.Response(
            200,
            json=envelope(
                {
                    "servers": BASE + "Exact%20name%2010?format=shadowrocket",
                    "rules": BASE + "10.synthetic-signature/shadowrocket.conf",
                }
            ),
        )

    server.on_shadowrocket = owner_changed
    await open_card(bot)
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert BASE not in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh"}
