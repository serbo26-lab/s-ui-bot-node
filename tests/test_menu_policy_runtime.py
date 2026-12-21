"""Current menu policy gates root entries without withdrawing authorized contextual routes."""

import pytest
from aiogram.types import ReplyKeyboardRemove

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.features.models import MENU_FEATURES, Feature
from sui_bot.features.repository import FeatureRepository
from sui_bot.prototype.copy import Copy
from sui_bot.prototype.presenter import Presenter
from sui_bot.telegram.menu.keyboard import MenuKeyboard
from tests.support.telegram_app import create_harness


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def configure(app, feature, enabled):
    repository = FeatureRepository(app.database)
    current = await repository.get()
    return await repository.configure(feature, enabled, expected_revision=current.revision)


def labels(markup):
    return [button.text for row in markup.keyboard for button in row]


async def test_trial_is_its_own_first_row_only_when_enabled(app):
    keyboard = MenuKeyboard(
        ContentRepository(app.database), FeatureRepository(app.database), lambda actor: actor == 1
    )
    initial = await keyboard.build(1)
    assert len(initial.keyboard[0]) == 1
    assert initial.keyboard[0][0].text == "🎁 Тестовый доступ"
    await configure(app, Feature.TRIAL, False)
    hidden = await keyboard.build(1)
    assert len(hidden.keyboard[0]) == 2
    assert hidden.keyboard[0][0].text == "🛍 Купить подписку"
    assert "🎁 Тестовый доступ" not in labels(hidden)
    assert hidden.is_persistent is False
    assert not hidden.one_time_keyboard


async def test_admin_is_only_from_configured_role_and_cannot_be_hidden_by_flags(app):
    content = ContentRepository(app.database)
    policy = FeatureRepository(app.database)
    keyboard = MenuKeyboard(content, policy, lambda actor: actor == 1)
    assert "🛠 Администратор" in labels(await keyboard.build(1))
    assert "🛠 Администратор" not in labels(await keyboard.build(2))
    for selected in MENU_FEATURES:
        await configure(app, selected, False)
    assert labels(await keyboard.build(1)) == ["🛠 Администратор"]
    assert isinstance(await keyboard.build(2), ReplyKeyboardRemove)


async def test_empty_customer_keyboard_has_an_explicit_sql_message_and_no_admin_button(app):
    for selected in MENU_FEATURES:
        await configure(app, selected, False)
    presenter = Presenter(app.bot, Copy(ContentRepository(app.database)))
    await presenter.menu(2)
    message = app.session.calls[-1]
    assert "нет доступных разделов" in message.text
    assert isinstance(message.reply_markup, ReplyKeyboardRemove)
    await ContentRepository(app.database).update("welcome", RichText(""), 1)
    await presenter.start(2)
    assert app.session.calls[-1].text == message.text


@pytest.mark.parametrize(
    "feature,key",
    [
        (Feature.CATALOG, "catalog"),
        (Feature.SUBSCRIPTIONS, "subscriptions"),
        (Feature.PROFILE, "profile"),
        (Feature.TRIAL, "trial"),
        (Feature.PROXY, "proxy"),
        (Feature.SUPPORT, "support"),
        (Feature.FAQ, "faq"),
    ],
)
async def test_hidden_reply_button_is_rejected_and_returns_current_keyboard(app, feature, key):
    content = ContentRepository(app.database)
    await configure(app, feature, False)
    label = (await content.get("menu." + key)).text
    before = len(app.session.calls)
    await app.text(label)
    response, cleanup = app.session.calls[-2:]
    assert cleanup.__api_method__ == "deleteMessage"
    assert response.__api_method__ == "sendMessage"
    assert "сейчас выключен" in response.text
    assert label not in labels(response.reply_markup)
    assert len(app.session.calls) > before


@pytest.mark.parametrize(
    "feature,command",
    [(Feature.FAQ, "/faq"), (Feature.SUPPORT, "/support"), (Feature.CATALOG, "/catalog")],
)
async def test_hidden_root_commands_do_not_open_the_feature(app, feature, command):
    await configure(app, feature, False)
    await app.text(command)
    assert "сейчас выключен" in app.session.calls[-1].text


async def test_hidden_root_request_cannot_be_captured_as_new_information_text(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("information")
    await app.click("body")
    await app.click("edit")
    await configure(app, Feature.FAQ, False)
    await app.text("❓ FAQ")
    assert "сейчас выключен" in app.card_text()
    assert (await ContentRepository(app.database).get("information.body")).text == ""


async def test_hidden_faq_root_preserves_existing_browse_context(app):
    entry = await app.article("Guide", body=RichText("Existing help"))
    await app.text("/faq")
    await configure(app, Feature.FAQ, False)
    await app.click("open_" + str(entry.id))
    assert (await app.view()).state.route == "faq.browse"
    assert "Existing help" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == "faq.browse"


async def test_existing_support_card_survives_hidden_support_root(app):
    await app.text("/support")
    await app.click("create")
    await app.text("Existing support message")
    assert "Сохранено" in app.card_text()
    await app.text("/support")
    await app.click("ticket_0")
    before = await app.view()
    await configure(app, Feature.SUPPORT, False)
    await app.click("refresh")
    assert (await app.view()).state.route == before.state.route
    assert "Existing support message" in app.card_text()


async def test_obsolete_purchase_preview_is_blocked_without_claiming_an_invoice(app):
    await configure(app, Feature.CATALOG, False)
    await app.click("invoice:month", data="demo:invoice:month", message_id=10)
    assert "сейчас выключен" in app.session.calls[-1].text
    assert app.session.calls[-1].show_alert


async def test_information_keeps_its_existing_withdrawn_card_semantics(app):
    await app.text("/information")
    assert (await app.view()).state.route == "information.public"
    assert "сейчас недоступен" in app.card_text()


async def test_whitespace_is_still_valid_intake_for_the_current_text_form(app):
    await app.text("/admin")
    await app.click("interface")
    await app.click("information")
    await app.click("body")
    await app.click("edit")
    await app.text(" ")
    assert "ещё не сохранено" in app.card_text()


async def test_missing_policy_hides_user_entries_but_keeps_admin_access(app):
    async with app.database.transaction() as connection:
        await connection.execute("DELETE FROM feature_flags WHERE key='trial'")
    await app.text("/menu")
    assert labels(app.session.calls[-1].reply_markup) == ["🛠 Администратор"]
    await app.text("❓ FAQ")
    assert "сейчас выключен" in app.card_text()
    await app.text("/admin")
    assert (await app.view()).state.route == "admin.home"


async def test_bulk_copy_retains_order_entities_empty_values_and_tombstones(app):
    content = ContentRepository(app.database)
    value = RichText("Native text", (Entity("italic", 0, 6),))
    await content.seed({"batch.native": value, "batch.empty": RichText("")})
    assert await content.get_many(("batch.empty", "batch.native", "batch.native")) == (
        RichText(""),
        value,
        value,
    )
    assert await content.get_many(()) == ()
    await content.delete("batch.native", 1)
    with pytest.raises(KeyError):
        await content.get_many(("batch.native",))
    with pytest.raises(ValueError):
        await content.get_many(("batch.empty",) * 129)


async def test_hiding_a_single_button_keeps_the_other_agreed_pairs_and_footer(app):
    keyboard = MenuKeyboard(
        ContentRepository(app.database), FeatureRepository(app.database), lambda actor: actor == 1
    )
    await configure(app, Feature.CATALOG, False)
    await configure(app, Feature.INFORMATION, True)
    result = await keyboard.build(1)
    assert [len(row) for row in result.keyboard] == [1, 1, 2, 2, 1, 1]
    assert result.keyboard[-1][0].text == "🛠 Администратор"
