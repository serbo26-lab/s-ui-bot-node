"""Independent period editing runs through the actual composed Telegram dispatcher."""

import pytest
from aiogram.types import Chat, Message, PhotoSize, User

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.catalog.periods.interaction import FEATURE
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.catalog.periods.values import PeriodField, PeriodValues
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.catalog.params import OFFER, PERIOD, PERIOD_FORM, PERIODS
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import NOW, OWNER, Harness, create_harness
from tests.test_catalog_browser import create, directory


@pytest.fixture
async def app(tmp_path):
    return await create_harness(tmp_path)


async def period_form(app):
    key = await create(app)
    await app.click("periods")
    await app.click("new")
    return key


async def field(app, selected, text):
    await app.click(selected)
    await app.text(text)


async def configure(app, *, quota="10"):
    await field(app, "days", "30")
    await field(app, "price", "100,25")
    await app.click("quota")
    if quota is None:
        await app.click("unlimited")
    else:
        await app.text(quota)


async def current_input(app):
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE)
    return await inputs.current(1, now=NOW)


async def test_full_finite_period_review_saves_once_and_returns_to_original_list_offer_and_catalog(
    app,
):
    key = await create(app)
    offer = await app.view()
    await app.click("periods")
    original = await app.view()
    await app.click("new")
    form = await app.view()
    assert form.state.route == PERIOD_FORM
    assert "save" not in form.state.actions
    await configure(app)
    await app.click("reset_on")
    assert "save" not in (await app.view()).state.actions
    await field(app, "reset_days", "7")
    await app.click("disable")
    assert "Сброс трафика: каждые 7 дн." in app.card_text()
    assert "выключен" in app.card_text()
    assert (await CatalogDrafts(app.database).get(key)).periods == ()
    duplicate, source_message = app.button_data("save"), app.session.card_id
    await app.click("save")
    card = await app.view()
    saved = await CatalogDrafts(app.database).get(key)
    assert card.state.route == PERIOD
    assert card.parent_token == original.token
    assert saved.periods[0].key == "period_" + form.state.params["form_id"]
    assert saved.periods[0].terms == PeriodTerms(
        days=30, price_minor=10025, quota_bytes=10 * 1_073_741_824, auto_reset=True, reset_days=7
    )
    assert not saved.periods[0].enabled
    assert await current_input(app) is None
    await app.click("save", data=duplicate, message_id=source_message)
    assert await CatalogDrafts(app.database).get(key) == saved
    await app.click("back")
    assert (await app.view()).state.params == original.state.params
    await app.click("back")
    assert (await app.view()).state.route == OFFER
    assert (await app.view()).state.params["key"] == offer.state.params["key"]
    assert "Периодов: 1" in app.card_text()
    await app.click("back")
    assert (await app.view()).state.route == "admin.catalog.directory"


async def test_invalid_numeric_input_review_return_and_explicit_unlimited(app):
    key = await period_form(app)
    await app.click("price")
    for text in ("0,01", "0,99"):
        await app.text(text)
        assert (await current_input(app)).awaiting
        assert "1 рубль" in app.card_text()
    await app.text("1,005")
    assert (await current_input(app)).awaiting
    assert "значение не подходит" in app.card_text()
    await app.text("99,50")
    assert not (await current_input(app)).awaiting
    await app.text("999")
    assert "выберите нужное поле" in app.card_text()
    await app.click("days")
    await app.click("review")
    assert not (await current_input(app)).awaiting
    await field(app, "days", "45")
    await app.click("quota")
    await app.click("unlimited")
    assert "reset_on" not in (await app.view()).state.actions
    await app.click("save")
    saved = (await CatalogDrafts(app.database).get(key)).periods[0]
    assert saved.terms == PeriodTerms(days=45, price_minor=9950, quota_bytes=None)


async def test_period_prompt_and_staged_identity_survive_dispatcher_reconstruction(app):
    key = await period_form(app)
    identity = (await app.view()).state.params["form_id"]
    await app.click("days")
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await restarted.text("60")
    assert (await restarted.view()).state.params["form_id"] == identity
    await field(restarted, "price", "150")
    await restarted.click("quota")
    await restarted.click("unlimited")
    await restarted.click("save")
    saved = (await CatalogDrafts(app.database).get(key)).periods[0]
    assert saved.key == "period_" + identity
    assert saved.terms.days == 60


async def test_existing_period_edit_preserves_key_and_all_sibling_terms(app):
    key = await period_form(app)
    await configure(app, quota=None)
    await app.click("save")
    drafts = CatalogDrafts(app.database)
    original = await drafts.get(key)
    terms = PeriodTerms(days=90, price_minor=17500, quota_bytes=None)
    await drafts.add_period(key, "sibling", terms, expected_revision=original.revision, now=NOW)
    await app.click("refresh")
    await app.click("edit")
    await field(app, "days", "45")
    await app.click("save")
    saved = await drafts.get(key)
    assert saved.periods[0].key == original.periods[0].key
    assert saved.periods[0].terms.days == 45
    assert saved.periods[0].terms.price_minor == original.periods[0].terms.price_minor
    assert saved.periods[1].terms == terms
    assert (await app.view()).state.route == PERIOD


async def test_conflict_retains_staged_review_then_cancel_restores_current_source(app):
    key = await period_form(app)
    await configure(app, quota=None)
    staged = await app.view()
    drafts = CatalogDrafts(app.database)
    await drafts.edit_metadata(
        key, OfferMetadata(title="Concurrent title"), expected_revision=1, now=NOW
    )
    await app.click("save")
    assert (await app.view()).token == staged.token
    assert (await drafts.get(key)).periods == ()
    assert not (await current_input(app)).awaiting
    alerts = [call for call in app.session.calls if call.__api_method__ == "answerCallbackQuery"]
    assert "Тариф изменился" in alerts[-1].text
    await app.click("back")
    assert (await app.view()).state.route == PERIODS
    assert "Concurrent title" in app.card_text()
    assert await current_input(app) is None


async def test_cancel_and_menu_exit_cannot_apply_old_period_controls(app):
    key = await period_form(app)
    await configure(app, quota=None)
    old, source_message = app.button_data("save"), app.session.card_id
    await app.text("/admin")
    await app.click("save", data=old, message_id=source_message)
    assert (await CatalogDrafts(app.database).get(key)).periods == ()
    assert await current_input(app) is None


async def test_wrong_actor_and_lost_admin_permission_cannot_apply_terms(app):
    key = await period_form(app)
    await configure(app, quota=None)
    save = app.button_data("save")
    stranger = User(id=200, is_bot=False, first_name="Other")
    await app.click("save", data=save, actor=stranger)
    assert (await CatalogDrafts(app.database).get(key)).periods == ()
    changed = app.settings.model_copy(update={"administrators": (900,)})
    denied = Harness(app.bot, app.database, changed, app.session)
    denied.updates = app.updates
    await denied.click("save", data=save)
    assert (await CatalogDrafts(app.database).get(key)).periods == ()


async def test_creation_and_editing_return_to_the_same_period_page(app):
    key = await create(app)
    drafts = CatalogDrafts(app.database)
    for index in range(23):
        await drafts.add_period(
            key,
            f"example_{index}",
            PeriodTerms(days=30, price_minor=10000, quota_bytes=None),
            expected_revision=index + 1,
            now=NOW,
        )
    await app.click("refresh")
    await app.click("periods")
    await app.click("next")
    page = (await app.view()).state.params
    assert page["page"] == 2
    await app.click("new")
    await configure(app, quota=None)
    await app.click("save")
    await app.click("back")
    assert (await app.view()).state.params == page
    await app.click("period_0")
    await app.click("edit")
    await field(app, "days", "60")
    await app.click("save")
    await app.click("back")
    assert (await app.view()).state.params == page


async def test_lost_post_commit_presentation_recovers_without_duplicating_a_period(
    app, monkeypatch
):
    key = await period_form(app)
    await configure(app, quota=None)
    old, source_message = app.button_data("save"), app.session.card_id
    transport = app.session.make_request

    async def lost(bot, method, timeout=None):
        result = await transport(bot, method, timeout)
        if method.__api_method__ == "editMessageReplyMarkup":
            raise TimeoutError("Synthetic lost acknowledgement")
        return result

    monkeypatch.setattr(app.session, "make_request", lost)
    with pytest.raises(TimeoutError):
        await app.click("save")
    monkeypatch.setattr(app.session, "make_request", transport)
    assert (await PeriodQueries(app.database).page(key)).total == 1
    restarted = Harness(app.bot, app.database, app.settings, app.session)
    restarted.updates = app.updates
    await directory(restarted)
    await restarted.click("offer_0")
    await restarted.click("periods")
    await restarted.click("period_0")
    assert "100,25 ₽" in restarted.card_text()
    await restarted.click("save", data=old, message_id=source_message)
    assert (await PeriodQueries(app.database).page(key)).total == 1


async def test_close_only_discards_the_unsaved_period_form(app):
    key = await period_form(app)
    original = await CatalogDrafts(app.database).get(key)
    await configure(app, quota=None)
    await app.click("close")
    assert await CatalogDrafts(app.database).get(key) == original
    assert await current_input(app) is None


async def test_non_text_input_keeps_the_numeric_prompt_and_the_next_answer_can_be_used(app):
    key = await period_form(app)
    await app.click("days")
    app.session.counter += 1
    await app.feed(
        message=Message(
            message_id=app.session.counter,
            date=NOW,
            chat=Chat(id=1, type="private"),
            from_user=OWNER,
            photo=[PhotoSize(file_id="synthetic", file_unique_id="synthetic", width=1, height=1)],
        )
    )
    assert (await current_input(app)).awaiting
    assert "значение не подходит" in app.card_text()
    await app.text("45")
    assert not (await current_input(app)).awaiting
    assert "45 дн." in app.card_text()
    assert (await CatalogDrafts(app.database).get(key)).periods == ()


async def test_two_close_quotas_stay_distinct_during_create_and_edit(app):
    key = await period_form(app)
    await configure(app, quota="1,001")
    for value in ("1,001", "1,004"):
        if value == "1,004":
            await app.click("edit")
            await field(app, "quota", value)
        assert f"{value} ГБ" in app.card_text(focused=True)
        await app.click("save")
        assert f"{value} ГБ" in app.card_text(focused=True)
        saved = await CatalogDrafts(app.database).get(key)
        assert len(saved.periods) == 1
        terms = saved.periods[0].terms
        assert terms.quota_bytes == PeriodValues().capture(PeriodField.QUOTA, value).quota_bytes
        assert terms.price_minor == 10025
