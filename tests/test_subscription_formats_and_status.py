"""Exercise format policy and native observations through the composed Telegram screens."""

from urllib.parse import quote

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.native.models import NativeClient
from tests.native_panel_fixtures import detail, envelope
from tests.native_panel_fixtures import native_settings as native_settings
from tests.test_subscription_browser import AccessServer, open_card
from tests.test_subscription_browser import app as app

BASE = "https://format.example.test/sub/"
MISSING = "Ссылки подключения пока недоступны."


async def set_format(bot, feature, enabled):
    policy = FeatureRepository(bot.database)
    snapshot = await policy.get()
    await policy.configure(feature, enabled, expected_revision=snapshot.revision)


def advertised():
    return httpx.Response(
        200,
        json=envelope(
            {
                "subURI": BASE,
                "subDeliveryFormats": ["plain", "clash", "happ", "json", "shadowrocket"],
                "subImportFormats": ["clash", "happ", "shadowrocket"],
            }
        ),
    )


def buttons(bot):
    return [button for row in bot.session.markup.inline_keyboard for button in row]


async def test_hidden_formats_skip_native_reads_and_stay_silent(app):
    bot, server, _ = app
    server.on_base = advertised
    await open_card(bot)
    assert not any(call.url.path.endswith("/shadowrocket/links") for call in server.calls)
    assert any(button.copy_text for button in buttons(bot))
    await set_format(bot, Feature.SUB_HAPP, False)
    await set_format(bot, Feature.SUB_CLASH, False)
    server.calls.clear()
    await bot.click("refresh")
    assert not any(
        call.url.path.endswith(("/load", "/shadowrocket/links")) for call in server.calls
    )
    assert MISSING not in bot.card_text()
    assert BASE not in bot.card_text()
    assert not any(button.url or button.copy_text for button in buttons(bot))


async def test_only_selected_format_unavailable_and_recovery(app):
    bot, server, _ = app
    await set_format(bot, Feature.SUB_HAPP, False)
    await set_format(bot, Feature.SUB_CLASH, False)
    await set_format(bot, Feature.SUB_SHADOWROCKET, True)
    await open_card(bot)
    assert MISSING in bot.card_text()  # Old panel does not advertise this format.
    server.on_base = advertised
    server.on_shadowrocket = lambda _: httpx.Response(200, json=envelope({"problem": "access"}))
    await bot.click("refresh")
    assert bot.card_text().count(MISSING) == 1
    assert "Exact name 10" in bot.card_text()
    assert not any(button.url or button.copy_text for button in buttons(bot))
    await set_format(bot, Feature.SUB_CLASH, True)
    await bot.click("refresh")
    assert MISSING not in bot.card_text()
    assert "?format=clash" in bot.card_text()


async def test_each_format_tracks_the_selected_subscription(app):
    bot, server, _ = app
    server.on_base = advertised

    def shadowrocket(identifier):
        root = BASE + quote(server.cards[identifier]["name"], safe="")
        return httpx.Response(
            200,
            json=envelope(
                {
                    "servers": root + "?format=shadowrocket",
                    "rules": BASE + f"{identifier}.synthetic/shadowrocket.conf",
                    "install": root + "/shadowrocket/install",
                }
            ),
        )

    server.on_shadowrocket = shadowrocket
    for feature in (Feature.SUB_JSON, Feature.SUB_PLAIN, Feature.SUB_SHADOWROCKET):
        await set_format(bot, feature, True)
    await open_card(bot)
    for action, identifier in (("refresh", 10), ("next", 11), ("previous", 10)):
        await bot.click(action)
        root = BASE + f"Exact%20name%20{identifier}"
        copies = [button.copy_text.text for button in buttons(bot) if button.copy_text]
        assert len(copies) == 6
        assert set(copies) == {
            root,
            BASE + f"{identifier}.synthetic/shadowrocket.conf",
            *(root + "?format=" + kind for kind in ("clash", "happ", "json", "shadowrocket")),
        }
        assert {button.url for button in buttons(bot) if button.url} == {
            root + "?format=import-clash",
            root + "?format=import-happ",
            root + "/shadowrocket/install",
        }


@pytest.mark.parametrize("paused", [True, False])
async def test_verified_pause_reason_matches_across_customer_and_staff(app, monkeypatch, paused):
    bot, server, panel = app
    panel.settings = panel.settings.model_copy(update={"conditional_client_writes": True})
    server.cards = {key: server.cards[key] for key in (10, 11)}
    server.cards[10].update(enable=False, volume=12, up=5, down=7)
    original = AccessServer.__call__

    def guarded(self, request):
        if not request.url.path.endswith("/clientForSave"):
            return original(self, request)
        identifier = int(request.url.params["id"])
        view = {
            "client": dict(self.cards[identifier], inbounds=[], remark=""),
            "revision": "a" * 64,
            "quotaPaused": paused and identifier == 10,
        }
        return httpx.Response(200, json=envelope(view))

    monkeypatch.setattr(AccessServer, "__call__", guarded)
    expected = "🟠 Трафик исчерпан" if paused else "⚪ Отключена"
    await open_card(bot)
    assert expected in bot.card_text()
    await bot.text("/admin")
    await bot.click("users")
    await bot.click("user_0")
    assert "Статус: " + expected in bot.card_text()
    assert "Платные: 1" in bot.card_text()


async def test_invalid_delivery_observations_preserve_access_and_valid_rows(app):
    bot, server, _ = app
    server.cards = {key: server.cards[key] for key in (10, 11)}
    server.cards[10]["subscription_fetches"] = {"happ": None, "clash": 0}
    server.cards[11]["subscription_fetches"] = "unavailable"
    await open_card(bot)
    assert "?format=happ" in bot.card_text()
    await bot.click("next")
    assert "?format=clash" in bot.card_text()
    await bot.text("/admin")
    await bot.click("users")
    await bot.click("user_0")
    assert "Clash Mi: не зафиксировано" in bot.card_text()
    assert "Happ:" not in bot.card_text()
    assert "Последние выдачи подписок: нет данных" in bot.card_text()


@pytest.mark.parametrize("invalid", [None, -1, True, "9", 2**63, []])
def test_only_optional_telemetry_is_tolerant(invalid):
    row = detail(subscription_fetches={"clash": 9, "happ": invalid})
    card = NativeClient.model_validate(row)
    assert card.subscription_fetches == {"clash": 9}
    assert "subscription_fetches" not in card.model_dump()
    with pytest.raises(ValidationError):
        NativeClient.model_validate(dict(row, up=invalid))
