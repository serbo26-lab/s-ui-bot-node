"""Composed Telegram cards use native GETs, real SQL, current ownership and bounded state."""

from datetime import timedelta
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx
import pytest
from aiogram.types import User

from sui_bot.catalog.markers.repository import CatalogMarkers
from sui_bot.catalog.models import OfferMetadata
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.telegram.subscriptions.params import SUBSCRIPTIONS
from tests.native_panel_fixtures import detail, envelope, summary
from tests.native_panel_fixtures import native_settings as native_settings
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, Harness, create_harness


class AccessServer:
    def __init__(self):
        self.cards = {
            key: detail(
                id=key,
                name="Exact name " + str(key),
                desc="TGID=1 PLAN=sample",
                expiry=int((NOW + timedelta(days=10)).timestamp()),
                volume=0,
            )
            for key in range(10, 17)
        }
        self.calls, self.failed = [], False
        self.ip_response = None
        self.on_base = None
        self.on_shadowrocket = None

    def __call__(self, request):
        self.calls.append(request)
        assert request.method == "GET"
        assert request.headers["Token"] == "synthetic-native-token"
        if request.url.path.endswith("/apiv2/antiabuse/clients"):
            identifier = int(request.url.params["ids"])
            assert identifier in self.cards
            if self.ip_response is None:
                return httpx.Response(503)
            return httpx.Response(200, json=envelope(self.ip_response(identifier)))
        if self.failed:
            return httpx.Response(503)
        if request.url.path.endswith("/apiv2/shadowrocket/links"):
            identifier = int(request.url.params["id"])
            assert identifier in self.cards
            if self.on_shadowrocket is None:
                return httpx.Response(404)
            return self.on_shadowrocket(identifier)
        if request.url.path.endswith("/apiv2/load"):
            if self.on_base is not None:
                reply = self.on_base()
                if isinstance(reply, httpx.Response):
                    return reply
            return httpx.Response(
                200,
                json=envelope(
                    {
                        "subURI": "https://sub.example.test/access/",
                        "subImportFormats": ["clash", "happ"],
                    }
                ),
            )
        assert request.url.path.endswith("/apiv2/clients")
        identifier = request.url.params.get("id")
        if identifier is not None:
            cards = [self.cards[int(identifier)]] if int(identifier) in self.cards else []
        else:
            cards = [
                summary(**{k: v for k, v in card.items() if k in summary()})
                for card in self.cards.values()
            ]
        return httpx.Response(200, json=envelope({"clients": cards}))


@pytest.fixture
async def app(tmp_path, native_settings):
    server = AccessServer()
    async with NativePanelClient(native_settings, transport=httpx.MockTransport(server)) as panel:
        app = await create_harness(tmp_path, panel=panel)
        await CatalogDrafts(app.database).create(
            "sample", OfferMetadata(title="Configured tariff"), now=NOW
        )
        yield app, server, panel


async def open_card(app):
    await app.text("/subscriptions")
    assert (await app.view()).state.route == SUBSCRIPTIONS


async def test_first_card_and_arrows_handle_seven_accesses_in_the_same_message(app):
    bot, server, _ = app
    await open_card(bot)
    first = bot.session.card_id
    assert "1 из 7" in bot.card_text()
    assert "Exact name 10" in bot.card_text()
    assert "Configured tariff" in bot.card_text()
    assert "🟢 Активна" in bot.card_text()
    assert "Трафик: безлимит" in bot.card_text()
    assert "Лимит IP: нет данных" in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh", "next", "note"}
    await bot.click("next")
    assert bot.session.card_id == first
    assert "2 из 7" in bot.card_text()
    assert "Exact name 11" in bot.card_text()
    await bot.click("previous")
    assert "Exact name 10" in bot.card_text()
    assert all(call.method == "GET" for call in server.calls)


@pytest.mark.parametrize(
    "name,label",
    [
        ("Exact name 10", "Exact name 10"),
        ("Archived-plan-existing-client-1234", "Archived…1234"),
        ("Квартира для родителей 2026", "Квартира…2026"),
    ],
)
async def test_one_manual_subscription_has_no_arrows_and_no_payment_history_gate(app, name, label):
    bot, server, _ = app
    server.cards = {10: server.cards[10] | {"name": name, "desc": "TGID=1 PLAN=sample MANUAL=1"}}
    await open_card(bot)
    assert "1 из 1" not in bot.card_text()
    assert label in bot.card_text().splitlines()
    assert f"/access/{quote(name, safe='')}?format=clash" in bot.card_text()
    assert set((await bot.view()).state.actions) == {"refresh", "note"}
    await bot.text("/profile")
    assert label in bot.card_text().splitlines()
    assert server.cards[10]["name"] == name
    assert all(call.method == "GET" for call in server.calls)


def ip_status(identifier, *, enabled=True, row=None):
    status = {
        "client_id": identifier,
        "limit": 4,
        "limit_source": "client",
        "requested_revision": 2,
        "available": True,
        "active_count": 0,
    }
    return {"enabled": enabled, "clients": [status | (row or {})]}


async def test_ip_limit_and_observed_zero_are_read_for_the_selected_subscription(app):
    bot, server, _ = app
    server.ip_response = lambda identifier: ip_status(
        identifier, row={"limit": 4 if identifier == 10 else 0, "active_count": identifier - 10}
    )
    await open_card(bot)
    assert "Лимит IP: 4" in bot.card_text()
    assert "Активных IP: 0" in bot.card_text()
    await bot.click("next")
    assert "Лимит IP: без лимита" in bot.card_text()
    assert "Активных IP: 1" in bot.card_text()
    assert server.calls[-2].url.params["ids"] == "11"


async def test_disabled_or_incomplete_ip_observations_do_not_imply_zero_active_ips(app):
    bot, server, _ = app
    server.ip_response = lambda identifier: ip_status(identifier, enabled=False)
    await open_card(bot)
    assert "Лимит IP: ограничение выключено" in bot.card_text()
    assert "Активных IP: нет данных" in bot.card_text()
    server.ip_response = lambda identifier: ip_status(identifier, row={"available": False})
    await bot.click("refresh")
    assert "Лимит IP: 4" in bot.card_text()
    assert "Активных IP: нет данных" in bot.card_text()
    server.ip_response = lambda identifier: ip_status(identifier, row={"client_id": identifier + 1})
    await bot.click("refresh")
    assert "Лимит IP: нет данных" in bot.card_text()
    assert "Exact name 10" in bot.card_text()


async def test_ip_observation_is_discarded_when_card_identity_changes_during_the_read(app):
    bot, server, _ = app

    def replace_before_detail(identifier):
        server.cards[identifier]["createdAt"] += 1
        return ip_status(identifier)

    server.ip_response = replace_before_detail
    await open_card(bot)
    assert "Exact name 10" in bot.card_text()
    assert "Лимит IP: нет данных" in bot.card_text()
    assert "Активных IP: нет данных" in bot.card_text()


async def test_alias_is_read_from_sql_and_hidden_tariff_does_not_hide_existing_access(app):
    bot, server, _ = app
    await CatalogMarkers(bot.database).add("old_name", "sample")
    server.cards = {10: server.cards[10] | {"desc": "TGID=1 PLAN=old_name"}}
    async with bot.database.transaction() as connection:
        await connection.execute("UPDATE catalog_offers SET state='hidden'")
    await open_card(bot)
    assert "Exact name 10" in bot.card_text()


async def test_old_trials_and_unmatched_descriptions_have_empty_state_without_detail_requests(app):
    bot, server, _ = app
    server.cards = {10: server.cards[10] | {"desc": "TEST TGID=1 PLAN=sample"}}
    await open_card(bot)
    assert "пока нет подписок" in bot.card_text()
    assert all(not call.url.params for call in server.calls)


@pytest.mark.parametrize(
    "change", [{"desc": "TGID=200 PLAN=sample"}, {"desc": ""}, {"desc": "TGID=1 PLAN=unknown"}]
)
async def test_current_owner_or_marker_change_cannot_disclose_the_old_target(app, change):
    bot, server, _ = app
    await open_card(bot)
    server.cards[10].update(change)
    await bot.click("refresh")
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert "Exact name" not in bot.card_text()
    assert (await bot.view()).state.params["client_id"] == 10


async def test_removed_selected_client_never_falls_back_to_another_owned_access(app):
    bot, server, _ = app
    await open_card(bot)
    server.cards.pop(10)
    await bot.click("refresh")
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert "Exact name 11" not in bot.card_text()


async def test_native_failure_is_unavailable_not_an_empty_list_and_refresh_recovers(app):
    bot, server, _ = app
    server.failed = True
    await open_card(bot)
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert "пока нет подписок" not in bot.card_text()
    server.failed = False
    await bot.click("refresh")
    assert "Exact name 10" in bot.card_text()


async def test_restart_retains_exact_selected_client_and_authorizes_again(app):
    bot, server, panel = app
    await open_card(bot)
    await bot.click("next")
    restored = Harness(bot.bot, bot.database, bot.settings, bot.session, panel=panel)
    restored.updates = bot.updates
    await restored.click("refresh")
    assert "Exact name 11" in restored.card_text()
    assert (await restored.view()).state.params["client_id"] == 11
    assert server.calls[-1].url.params["id"] == "11"


async def test_foreign_actor_and_lost_test_permission_issue_no_native_requests(app):
    bot, server, panel = app
    await open_card(bot)
    original = bot.button_data("refresh")
    before = len(server.calls)
    await bot.click("refresh", data=original, actor=User(id=200, is_bot=False, first_name="Other"))
    denied = Harness(
        bot.bot,
        bot.database,
        bot.settings.model_copy(update={"administrators": (900,)}),
        bot.session,
        panel=panel,
    )
    denied.updates = bot.updates
    await denied.click("refresh", data=original)
    assert len(server.calls) == before


async def test_unicode_label_and_native_sql_entities_survive_text_pagination(app):
    bot, server, _ = app
    name = "Exact 🌐Ω" + "name" * 800
    padding = "text" * 800
    server.cards = {10: server.cards[10] | {"name": name}}
    copy = ContentRepository(bot.database)
    await copy.update("access.body", RichText("{name}" + padding, (Entity("bold", 0, 6),)), 1)
    await open_card(bot)
    first = bot.session.contents[bot.session.card_id]
    assert "bold" in first.rich_message.model_dump_json()
    before = bot.card_text().split("\n", 1)[1].split("\nАдрес")[0]
    assert len(bot.button_data("text_next").encode()) <= 64
    await bot.click("text_next")
    after = bot.card_text().split("\n", 1)[1]
    assert (
        before + after
        == "Exact 🌐Ω…name" + padding + "\n\nПоследнее превышение лимита IP: нет данных"
    )
    assert "name" not in (await bot.view()).state.params


async def test_withdrawn_menu_blocks_root_but_durable_owned_refresh_remains_available(app):
    bot, server, _ = app
    await open_card(bot)
    data = bot.button_data("refresh")
    message_id = bot.session.card_id
    features = FeatureRepository(bot.database)
    flags = await features.get()
    await features.configure(Feature.SUBSCRIPTIONS, False, expected_revision=flags.revision)
    before = len(server.calls)
    await bot.text("/subscriptions")
    assert len(server.calls) == before
    await bot.click("refresh", data=data, message_id=message_id)
    assert "Exact name 10" in bot.card_text()
    assert len(server.calls) > before


async def test_missing_panel_config_is_explicit_and_never_uses_demo_values(tmp_path):
    bot = await create_harness(tmp_path)
    await open_card(bot)
    assert "Не удалось получить актуальные данные" in bot.card_text()
    await bot.click("refresh")
    await bot.click("close")


async def test_close_ends_the_view_without_a_panel_request(app):
    bot, server, _ = app
    await open_card(bot)
    before = list(server.calls)
    await bot.click("close")
    assert server.calls == before


@pytest.mark.parametrize("callback", ["demo:subscription", "demo:text:subscription", "demo:links"])
async def test_old_prototype_entries_open_native_cards_instead_of_synthetic_secrets(app, callback):
    bot, _, _ = app
    await bot.text("/menu")
    await bot.click("ignored", data=callback, message_id=bot.session.counter)
    assert (await bot.view()).state.route == SUBSCRIPTIONS
    assert "Exact name 10" in bot.card_text()
    assert "synthetic-secret" not in bot.card_text()


async def test_sql_menu_label_opens_real_subscription_data(app):
    bot, _, _ = app
    content = ContentRepository(bot.database)
    await content.update("menu.subscriptions", RichText("Owned access"), 1)
    await bot.text("Owned access")
    assert "Exact name 10" in bot.card_text()


async def test_contextual_help_returns_to_the_same_card_and_respects_withdrawal(app):
    from sui_bot.faq import instructions
    from sui_bot.faq.models import EntryDraft

    bot, _, _ = app
    article = await bot.faq.create(
        0,
        EntryDraft("Guide", RichText("Instructions")),
        expected_revision=await bot.faq.current_revision(),
        now=NOW,
    )
    await instructions.replace(bot.database, (article.id,), await bot.faq.current_revision())
    await open_card(bot)
    await bot.click("next")
    before = await bot.view()
    await bot.click("guide_0")
    assert "Instructions" in bot.card_text()
    await bot.click("back")
    assert before.state.params == (await bot.view()).state.params
    assert before.message_id == bot.session.card_id
    await instructions.replace(bot.database, (), await bot.faq.current_revision())
    await bot.click("guide_0")
    assert (await bot.view()).state.route == SUBSCRIPTIONS
    await bot.click("refresh")
    assert "guide_0" not in (await bot.view()).state.actions
    async with (
        bot.database.connect() as conn,
        conn.execute("SELECT telegram_id FROM monitoring_events WHERE kind='connection'") as cur,
    ):
        assert [row[0] for row in await cur.fetchall()] == [1]


async def test_staff_profile_pages_native_cards_without_revealing_links(app):
    bot, server, _ = app
    await bot.text("/admin")
    await bot.click("users")
    await bot.click("user_0")
    assert "Платные: 7" in bot.card_text()
    assert bot.card_text().count("Exact name") == 3
    assert "Exact name 16" in bot.card_text()
    assert "https://" not in bot.card_text()
    await bot.click("next")
    assert "Exact name 13" in bot.card_text()
    await bot.click("next")
    assert "Exact name 10" in bot.card_text()
    assert "next" not in (await bot.view()).state.actions
    server.failed = True
    await bot.click("refresh")
    assert "Подписки не проверены" in bot.card_text()
    assert "Платные: 0" not in bot.card_text()
    assert "Exact name" not in bot.card_text()


async def test_pager_never_opens_a_different_owner_or_includes_a_list(app):
    bot, server, _ = app
    await open_card(bot)
    message = bot.session.card_id
    for index in range(6):
        assert bot.card_text().count("Exact name") == 1
        assert f"Exact name {10 + index}" in bot.card_text()
        assert bot.session.card_id == message
        assert "directory" not in (await bot.view()).state.actions
        if index < 5:
            await bot.click("next")
    server.cards[16]["desc"] = "TGID=991 PLAN=sample"
    await bot.click("next")
    assert "Не удалось получить актуальные данные" in bot.card_text()
    assert "Exact name" not in bot.card_text()


async def test_profile_links_use_customer_identity_and_keep_support_separate(app):
    bot, _, _ = app
    await bot.text("/profile")
    assert "Активные подписки: 7" in bot.card_text()
    assert "Exact name" in bot.card_text()
    assert "https://" not in bot.card_text()
    rich = bot.session.contents[bot.session.card_id].rich_message
    assert rich.blocks[-1].type == "details"
    await bot.click("subscriptions")
    assert bot.card_text().count("Exact name") == 1
    await bot.text("/profile")
    assert "support" not in (await bot.view()).state.actions
    assert all("Поддержка" not in b.text for row in bot.session.markup.inline_keyboard for b in row)
    await bot.text("/support")
    await bot.click("create")
    await bot.text("Где взять ссылку на подписку?")
    assert "Открыто:" in bot.card_text()
    assert "Обновлено:" in bot.card_text()
    assert "profile" not in (await bot.view()).state.actions
    assert "my_profile" not in (await bot.view()).state.actions
    labels = {b.text for row in bot.session.markup.inline_keyboard for b in row}
    assert {"Закрыть", "Завершить обращение"} <= labels
    assert not {"ordinary", "native"} & (await bot.view()).state.actions.keys()
    assert "👤 Мой профиль" not in labels
    await bot.click("close")
    await bot.text("/profile")
    assert "Активные подписки: 7" in bot.card_text()
    assert "Открыто: 1" in bot.card_text()
    assert "support" not in (await bot.view()).state.actions


async def test_two_subscriptions_do_not_show_a_single_page_counter(app):
    bot, server, _ = app
    server.cards = {k: server.cards[k] for k in (10, 11)}
    server.cards[11]["expiry"] = 1
    await bot.text("/subscriptions")
    assert "1 из 1" not in bot.card_text()
    assert "1 из 2" in bot.card_text()
    await bot.click("next")
    assert "Срок истёк" in bot.card_text()
    assert "Осталось: 0 дн." in bot.card_text()
    assert "2 из 2" in bot.card_text()
    assert "next" not in (await bot.view()).state.actions
    assert "Exact name 11" in bot.card_text()
    assert "Подписка неактивна" in bot.card_text()
    assert "Exact%20name%2011" in bot.card_text()


async def test_account_keeps_customer_facts_when_panel_cannot_respond(app):
    bot, server, _ = app
    server.failed = True
    await bot.text("/profile")
    assert "Не удалось обновить подписки" in bot.card_text()
    assert "Нет активных подписок" not in bot.card_text()
    assert "В сервисе с" in bot.card_text()
    await bot.click("payments")
    assert "Заказов пока нет" in bot.card_text()


async def test_customer_last_excess_is_per_subscription_even_when_control_is_disabled(app):
    bot, server, _ = app
    occurred = int(NOW.timestamp()) - 3600
    shown = (NOW.astimezone(ZoneInfo("Europe/Moscow")) - timedelta(hours=1)).strftime(
        "%d.%m.%Y %H:%M"
    )
    server.ip_response = lambda identifier: ip_status(
        identifier,
        enabled=False,
        row={
            "client_created_at": server.cards[identifier]["createdAt"],
            "last_exceeded_at": occurred if identifier == 10 else 0,
        },
    )
    await open_card(bot)
    assert f"Последнее превышение лимита IP: {shown}" in bot.card_text()
    await bot.click("next")
    assert "Последнее превышение лимита IP: —" in bot.card_text()
    server.ip_response = lambda identifier: ip_status(
        identifier, row={"client_created_at": 999, "last_exceeded_at": occurred}
    )
    await bot.click("refresh")
    assert "Последнее превышение лимита IP: нет данных" in bot.card_text()
    assert "Лимит IP: нет данных" in bot.card_text()


async def test_staff_cards_show_own_ip_and_online_facts_for_inactive_subscription(app):
    bot, server, _ = app
    server.cards = {key: server.cards[key] for key in (10, 11)}
    occurred = int(NOW.timestamp()) - 3600
    server.cards[11]["expiry"] = int(NOW.timestamp()) - 60
    server.cards[11]["onlineAt"] = occurred
    server.cards[10]["onlineAt"] = 0
    server.ip_response = lambda identifier: ip_status(
        identifier,
        row={
            "client_created_at": server.cards[identifier]["createdAt"],
            "last_exceeded_at": occurred if identifier == 11 else 0,
            "limit": 4 if identifier == 11 else 2,
            "active_count": 0 if identifier == 11 else 1,
        },
    )
    await bot.text("/admin")
    await bot.click("users")
    await bot.click("user_0")
    body = bot.card_text()
    shown = (NOW.astimezone(ZoneInfo("Europe/Moscow")) - timedelta(hours=1)).strftime(
        "%d.%m.%Y %H:%M"
    )
    assert "Платные: 1" in body  # Active count, while both managed subscriptions are listed.
    assert "Exact name 11" in body
    assert "Exact name 10" in body
    assert f"Последний онлайн: {shown}" in body
    assert f"Последнее превышение лимита IP: {shown}" in body
    assert "Последний онлайн: —" in body
    assert "Последнее превышение лимита IP: —" in body
    assert "Лимит IP: 4" in body
    assert "Лимит IP: 2" in body
    assert "Активных IP: 0" in body
    assert "Активных IP: 1" in body
    assert "https://" not in body


async def test_staff_latest_deliveries_are_per_subscription_and_never_guess(app):
    bot, server, _ = app
    server.cards = {key: server.cards[key] for key in (10, 11)}
    timestamp = int(NOW.timestamp()) - 3600
    server.cards[10]["subscription_fetches"] = {"clash": timestamp, "happ": 0}
    await bot.text("/admin")
    await bot.click("users")
    await bot.click("user_0")
    body = bot.card_text()
    shown = (NOW.astimezone(ZoneInfo("Europe/Moscow")) - timedelta(hours=1)).strftime(
        "%d.%m.%Y %H:%M"
    )
    assert f"Clash Mi: {shown}" in body
    assert "Happ: не зафиксировано" in body
    assert "Последние выдачи подписок: нет данных" in body
    assert "https://" not in body
