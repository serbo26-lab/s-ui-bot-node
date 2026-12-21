"""One administrative card shares information state and confirms exact policy targets."""

import pytest

from sui_bot.features.models import Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.information.models import Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.telegram.menu.admin import MENU_CONFIRM, MENU_SETTINGS
from sui_bot.telegram.screens import ScreenPublisher
from tests.support.telegram_app import Harness, create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def open_menu(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("menu")


def repository(app):
    return FeatureRepository(app.database)


async def toggle(app, feature):
    view = await app.view()
    name = next(
        name for name, value in view.state.actions.items() if value.get("feature") == feature.value
    )
    await app.click(name)


@pytest.mark.parametrize("feature", list(Feature))
async def test_each_control_previews_explicit_target_then_returns_to_same_card(app, feature):
    await open_menu(app)
    origin = await app.view()
    before = await repository(app).get()
    await toggle(app, feature)
    assert (await app.view()).state.route == MENU_CONFIRM
    assert await repository(app).get() == before
    callback = app.button_data("confirm")
    await app.click("confirm")
    after = await repository(app).get()
    assert after.enabled(feature) != before.enabled(feature)
    assert (await app.view()).state.route == MENU_SETTINGS
    assert (await app.view()).parent_token == origin.parent_token
    await app.click("confirm", data=callback)
    assert await repository(app).get() == after
    await app.click("back")
    assert (await app.view()).state.route == "admin.home"


async def test_cancel_does_not_change_published_policy(app):
    await open_menu(app)
    before = await repository(app).get()
    await toggle(app, Feature.TRIAL)
    await app.click("back")
    assert await repository(app).get() == before
    assert (await app.view()).state.route == MENU_SETTINGS


async def test_confirmation_retains_target_and_context_through_restart(app):
    await open_menu(app)
    await toggle(app, Feature.RENEW)
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.click("confirm")
    assert not (await repository(app).get()).enabled(Feature.RENEW)
    assert (await repository(app).get()).enabled(Feature.CHANGE)
    await restarted.click("back")
    assert (await restarted.view()).state.route == "admin.home"


async def test_other_information_card_change_invalidates_unified_confirmation(app):
    await open_menu(app)
    await toggle(app, Feature.INFORMATION)
    information = InformationRepository(app.database)
    await information.configure(
        Visibility(enabled=False, feedback_enabled=False), expected_revision=1
    )
    await app.click("confirm")
    assert "уже изменились" in app.session.calls[-1].text
    shared = await information.get()
    assert not shared.visibility.enabled
    assert not shared.visibility.feedback_enabled


async def test_information_switch_has_one_effect_from_both_admin_entries(app):
    information = InformationRepository(app.database)
    await information.configure(
        Visibility(enabled=False, feedback_enabled=False), expected_revision=1
    )
    await open_menu(app)
    await toggle(app, Feature.INFORMATION)
    await app.click("confirm")
    await app.click("back")
    await app.click("information")
    assert "Раздел в меню: включено" in app.card_text()
    assert "Обратная связь: выключено" in app.card_text()
    await app.click("menu")
    await app.click("confirm")
    assert not (await repository(app).get()).enabled(Feature.INFORMATION)
    assert not (await information.get()).visibility.feedback_enabled


async def test_keyboard_preview_does_not_create_domain_actions_or_repeat_welcome(app):
    await open_menu(app)
    before = await repository(app).get()
    origin = await app.view()
    await app.click("preview")
    sent = next(
        call for call in reversed(app.session.calls) if call.__api_method__ == "sendMessage"
    )
    assert "только просмотр" in sent.text
    assert "Hello" not in sent.text
    assert sent.reply_markup.is_persistent is False
    assert await repository(app).get() == before
    assert (await app.view()).token == origin.token
    async with (
        app.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM catalog_offers") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


async def test_saved_choice_survives_publication_failure_without_a_second_toggle(app, monkeypatch):
    await open_menu(app)
    await toggle(app, Feature.TRIAL)

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Synthetic menu publication failure")

    with monkeypatch.context() as broken:
        broken.setattr(ScreenPublisher, "show", unavailable)
        with pytest.raises(RuntimeError, match="Synthetic menu"):
            await app.click("confirm")
    assert not (await repository(app).get()).enabled(Feature.TRIAL)
    await app.click("confirm")
    assert "уже изменились" in app.session.calls[-1].text
    await open_menu(app)
    assert not (await repository(app).get()).enabled(Feature.TRIAL)


async def test_revoked_admin_cannot_confirm_policy(app):
    await open_menu(app)
    await toggle(app, Feature.CATALOG)
    callback = app.button_data("confirm")
    settings = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, settings, app.session)
    denied.updates = app.updates
    await denied.click("confirm", data=callback)
    assert (await repository(app).get()).enabled(Feature.CATALOG)
