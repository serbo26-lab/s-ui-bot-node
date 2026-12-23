"""The composed application shares confirmed commands, current rights and SQL copy."""

from datetime import UTC, datetime

import pytest
from aiogram.types import MessageEntity

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.content.templates import TEMPLATES
from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.proxies.params import DETAIL, DIRECTORY, FORM, PUBLIC
from sui_bot.telegram.screens import ScreenPublisher
from sui_bot.telegram_proxies.form_store import FEATURE
from sui_bot.telegram_proxies.models import Mode, Settings
from sui_bot.telegram_proxies.repository import ProxyCatalog
from tests.support.telegram_app import Harness, create_harness
from tests.test_proxy_catalog import value


@pytest.fixture
async def app(tmp_path):
    result = await create_harness(tmp_path)
    try:
        yield result
    finally:
        await result.bot.session.close()


def catalog(app):
    return ProxyCatalog(app.database)


async def input_context(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE)
    return await inputs.current(1, now=datetime.now(UTC))


async def open_catalog(app):
    await app.text("/admin")
    await app.click("proxies")
    assert (await app.view()).state.route == DIRECTORY


async def stage(app, *, title="Example", url="tg://proxy?server=example.test&port=443"):
    await app.click("add")
    assert (await app.view()).state.route == FORM
    await app.text(title)
    await app.text(url)
    assert "Действие:" in app.card_text(focused=True)


async def create(app, **values):
    await stage(app, **values)
    await app.click("save")
    assert (await app.view()).state.route == DETAIL
    return (await app.view()).state.params["identifier"]


def urls(app):
    return [
        button.url for row in app.session.markup.inline_keyboard for button in row if button.url
    ]


async def test_last_admin_entry_adds_one_confirmed_link_and_restores_its_original_source(app):
    await app.text("/admin")
    actions = list((await app.view()).state.actions)
    assert actions[-1] == "proxies"
    await app.click("proxies")
    directory = await app.view()
    await stage(app)
    assert not (await catalog(app).read()).entries
    old = app.button_data("save")
    assert len(old.encode()) <= 64
    assert "example.test" not in old
    await app.click("save")
    assert (await app.view()).parent_token == directory.token
    assert len((await catalog(app).read()).entries) == 1
    await app.click("save", data=old)
    assert len((await catalog(app).read()).entries) == 1
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_invalid_plain_fields_and_review_only_text_never_publish(app):
    await open_catalog(app)
    await app.click("add")
    await app.text(" ")
    assert "Не принято" in app.card_text()
    await app.text("Valid title")
    await app.text("javascript:alert(1)")
    assert "Не принято" in app.card_text()
    assert not (await catalog(app).read()).entries
    await app.text("https://example.test/valid")
    await app.text("Must not replace the staged URL")
    assert "ожидает подтверждения" in app.card_text()
    await app.click("save")
    assert (await catalog(app).read()).entries[0].value.url == "https://example.test/valid"


@pytest.mark.parametrize(
    "action,replacement", [("title", "Changed"), ("url", "https://example.test/changed")]
)
async def test_field_edit_and_restart_keep_identity_and_other_field(app, action, replacement):
    await open_catalog(app)
    identifier = await create(app)
    previous = (await catalog(app).read()).entries[0]
    await app.click(action)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text(replacement)
    assert (await catalog(app).read()).entries[0] == previous
    await restarted.click("save")
    saved = (await catalog(app).read()).entries[0]
    assert saved.id == identifier
    assert getattr(saved.value, action) == replacement
    other = "url" if action == "title" else "title"
    assert getattr(saved.value, other) == getattr(previous.value, other)
    await restarted.click("back")
    assert (await restarted.view()).state.route == DIRECTORY


async def test_individual_modes_disable_and_global_menu_switch_share_current_visibility(app):
    await open_catalog(app)
    await create(app)
    await app.click("mode_public")
    assert (await catalog(app).read()).entries[0].value.mode == Mode.INHERIT
    await app.click("save")
    await app.text("/proxy")
    assert len(urls(app)) == 1
    assert (await app.view()).state.route == PUBLIC
    assert "refresh" not in (await app.view()).state.actions
    feature = FeatureRepository(app.database)
    await feature.configure(Feature.PROXY, False, expected_revision=(await feature.get()).revision)
    assert not (await catalog(app).read()).settings.enabled
    before = len(app.session.calls)
    await app.text("/proxy")
    assert "Раздел сейчас выключен" in app.card_text()
    assert not any(
        button.url
        for method in app.session.calls[before:]
        for row in getattr(getattr(method, "reply_markup", None), "inline_keyboard", ())
        for button in row
    )
    await open_catalog(app)
    await app.click("global_enabled")
    assert not (await feature.get()).enabled(Feature.PROXY)
    await app.click("save")
    assert (await feature.get()).enabled(Feature.PROXY)
    await app.click("entry_0")
    await app.click("enabled")
    await app.click("save")
    await app.text("/proxy")
    assert not urls(app)
    assert "нет доступных" in app.card_text(focused=True)
    assert "Страница 1 из 1" not in app.card_text(focused=True)


async def test_failed_native_rights_reveal_only_public_urls_and_keep_native_description(app):
    repository = catalog(app)
    await repository.add(value("Private"), revision=1, now=datetime.now(UTC))
    await repository.add(value("Public", Mode.PUBLIC), revision=2, now=datetime.now(UTC))
    content = ContentRepository(app.database)
    await content.update("proxy.body", RichText("Native heading", (Entity("bold", 0, 6),)), 1)
    await app.text("/proxy")
    assert len(urls(app)) == 1
    assert "Не удалось проверить" in app.card_text(focused=True)
    method = app.session.contents[app.session.card_id]
    assert any(entity.type == "bold" for entity in method.entities)
    assert "Native heading" in method.text
    feature = FeatureRepository(app.database)
    await feature.configure(Feature.PROXY, False, expected_revision=(await feature.get()).revision)
    await app.click("refresh")
    assert not urls(app)
    assert "недоступен" in app.card_text(focused=True)


async def test_second_page_confirmed_order_and_remove_restore_original_list(app):
    repository = catalog(app)
    for index in range(9):
        await repository.add(
            value("Example " + str(index)), revision=index + 1, now=datetime.now(UTC)
        )
    await open_catalog(app)
    await app.click("next")
    await app.click("entry_0")
    target = (await app.view()).state.params["identifier"]
    await app.click("up")
    await app.click("back")
    assert (await repository.read()).entries[-1].id == target
    await app.click("remove")
    await app.click("save")
    assert (await app.view()).state.route == DIRECTORY
    assert (await app.view()).state.params["page"] == 0
    assert len((await repository.read()).entries) == 8


async def test_stale_preview_and_deleted_entry_cancel_keep_navigation_usable(app):
    await open_catalog(app)
    identifier = await create(app)
    await app.click("title")
    await app.text("Stale rename")
    await catalog(app).remove(identifier, revision=2)
    await app.click("save")
    assert "уже изменились" in app.session.calls[-1].text
    await app.click("back")
    assert (await app.view()).state.route == DIRECTORY
    assert not (await catalog(app).read()).entries
    assert await input_context(app) is None


async def test_saved_receipt_recovers_after_card_failure_without_duplicate_insert(app, monkeypatch):
    await open_catalog(app)
    await stage(app)

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic publication failure")

    with monkeypatch.context() as broken:
        broken.setattr(ScreenPublisher, "show", unavailable)
        with pytest.raises(RuntimeError, match="Synthetic publication"):
            await app.click("save")
    assert len((await catalog(app).read()).entries) == 1
    await app.click("save")
    assert (await app.view()).state.route == DETAIL
    assert len((await catalog(app).read()).entries) == 1


async def test_public_pagination_and_description_pages_recheck_section_switch(app):
    repository = catalog(app)
    for index in range(9):
        await repository.add(
            value("Example " + str(index), Mode.PUBLIC), revision=index + 1, now=datetime.now(UTC)
        )
    content = ContentRepository(app.database)
    await content.update("proxy.body", RichText("Long " * 650), 1)
    await app.text("/proxy")
    assert len(urls(app)) == 8
    await app.click("next")
    assert len(urls(app)) == 1
    await app.click("text_next")
    assert (await app.view()).state.params["text_page"] == 1
    await repository.configure(Settings(enabled=False), revision=10)
    await app.click("previous")
    assert not urls(app)
    assert "недоступен" in app.card_text(focused=True)


async def test_revoked_administrator_and_menu_exit_cannot_save_staged_data(app):
    await open_catalog(app)
    await stage(app)
    old, message_id = app.button_data("save"), app.session.card_id
    denied = Harness(
        app.bot,
        app.database,
        app.settings.model_copy(update={"administrators": (900,)}),
        app.session,
    )
    denied.updates = app.updates
    await denied.click("save", data=old)
    assert not (await catalog(app).read()).entries
    app.updates = denied.updates
    await app.text("/menu")
    await app.click("save", data=old, message_id=message_id)
    assert not (await catalog(app).read()).entries
    assert await input_context(app) is None


@pytest.mark.parametrize("unicode_path", [False, True])
async def test_complete_native_title_and_url_fit_preview_and_detail_without_truncation(
    app, unicode_path
):
    await open_catalog(app)
    base = "https://example.test/"
    size = (2048 - len(base)) // 2 if unicode_path else 2048 - len(base)
    url = base + ("😀" if unicode_path else "x") * size
    await stage(app, title="😀" * 32, url=url)
    assert url in app.card_text(focused=True)
    assert len(app.card_text(focused=True).encode("utf-16-le")) // 2 <= 4096
    await app.click("save")
    assert url in app.card_text(focused=True)
    assert len(app.card_text(focused=True).encode("utf-16-le")) // 2 <= 4096


async def test_unicode_url_exceeding_complete_preview_bound_retains_input(app):
    await open_catalog(app)
    await app.click("add")
    await app.text("Example")
    await app.text("https://example.test/" + "😀" * 1500)
    assert "Не принято" in app.card_text()
    assert not (await catalog(app).read()).entries
    assert (await input_context(app)).awaiting


async def test_description_uses_existing_sql_text_editor_with_native_formatting_and_empty_save(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("texts")
    await app.click("slot_" + str(tuple(TEMPLATES).index("proxy.body")))
    assert (await app.view()).state.params["key"] == "proxy.body"
    assert "Приветствие" not in app.card_text()
    assert "Telegram-прокси" in app.card_text()
    await app.click("edit")
    assert "Описание Telegram-прокси" in app.card_text()
    captions = [b.text for row in app.session.markup.inline_keyboard for b in row]
    assert "Убрать описание" in captions
    assert "Убрать приветствие" not in captions
    await app.text(
        "Edited proxy information", entities=[MessageEntity(type="bold", offset=0, length=6)]
    )
    await app.click("save")
    current = await ContentRepository(app.database).get("proxy.body")
    assert current.text == "Edited proxy information"
    assert current.entities[0].type == "bold"
    await app.click("edit")
    await app.click("empty")
    await app.click("save")
    assert await ContentRepository(app.database).get("proxy.body") == RichText("")
