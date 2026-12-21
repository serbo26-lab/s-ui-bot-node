"""Period projections render staged conditions and offer context from SQL copy."""

import json
from dataclasses import replace

import pytest

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.catalog.periods.interaction import FEATURE, PeriodEdits
from sui_bot.catalog.periods.models import PeriodEditUnavailable
from sui_bot.catalog.periods.queries import PeriodQueries
from sui_bot.catalog.periods.store import cancel_context
from sui_bot.catalog.periods.values import GIB, PeriodField
from sui_bot.catalog.queries import CatalogQueries
from sui_bot.content.repository import ContentRepository
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.telegram.catalog.params import (
    PERIOD_FORM,
    PERIODS,
    InputFormParams,
    PeriodListParams,
    PeriodParams,
)
from sui_bot.telegram.catalog.period_form_views import PeriodFormViews
from sui_bot.telegram.catalog.period_values import decimal_ratio
from sui_bot.telegram.catalog.period_views import PeriodViews
from sui_bot.telegram.catalog.views import CatalogViews
from sui_bot.telegram.copy import SqlCopy
from tests.support.catalog_ledger import CatalogDrafts
from tests.support.telegram_app import create_harness
from tests.test_catalog_drafts import NOW
from tests.test_catalog_editing import source


@pytest.fixture
async def feature(tmp_path):
    app = await create_harness(tmp_path)
    drafts = CatalogDrafts(app.database)
    await drafts.create("example", OfferMetadata(title="Full <literal> tariff"), now=NOW)
    catalog = CatalogViews(CatalogQueries(app.database), SqlCopy(ContentRepository(app.database)))
    queries = PeriodQueries(app.database)
    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    edits = PeriodEdits(inputs)
    return (
        PeriodViews(queries, catalog),
        PeriodFormViews(catalog, queries),
        edits,
        drafts,
        await source(app.database),
    )


async def build(views, form):
    return await views.build(form, InputFormParams(form_id=form.id, revision=form.revision))


async def test_unconfigured_review_requires_explicit_values_and_keeps_offer_context(feature):
    _, forms, edits, drafts, origin = feature
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    frame = await build(forms, form)
    assert frame.state.route == PERIOD_FORM
    assert set(frame.state.actions) == {"days", "price", "quota", "disable"}
    assert "Full <literal> tariff" in frame.body.text
    assert "Срок: Не задано\nЦена: Не задано\n" in frame.body.text
    assert "ещё не сохранено" in frame.title.text
    assert "Full <literal> tariff" not in json.dumps(frame.state.model_dump())
    assert (await drafts.get("example")).periods == ()


async def test_ready_review_exposes_reset_interval_only_for_finite_quota(feature):
    _, forms, edits, _, origin = feature
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    form = await edits.stage(
        form.id,
        100,
        form.revision,
        2,
        lambda values: values.changed(
            days=30,
            price_minor=10025,
            quota_mode="limited",
            quota_bytes=2 * GIB,
            auto_reset=True,
            reset_days=7,
            enabled=False,
        ),
        now=NOW,
    )
    finite = await build(forms, form)
    assert {"save", "reset_off", "reset_days", "enable"} <= set(finite.state.actions)
    assert "100,25 ₽" in finite.body.text
    assert "2 ГБ" in finite.body.text
    assert "Сброс трафика: каждые 7 дн." in finite.body.text
    form = await edits.stage(
        form.id, 100, form.revision, 3, lambda values: values.unlimited(), now=NOW
    )
    unlimited = await build(forms, form)
    assert "save" in unlimited.state.actions
    assert not {"reset_off", "reset_on", "reset_days"} & set(unlimited.state.actions)
    assert "Безлимит" in unlimited.body.text


async def test_incomplete_reset_hides_save_and_quota_prompt_offers_explicit_unlimited(feature):
    _, forms, edits, _, origin = feature
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    form = await edits.stage(
        form.id,
        100,
        form.revision,
        2,
        lambda values: (
            values.changed(days=30, price_minor=10000).capture(PeriodField.QUOTA, "10").reset(True)
        ),
        now=NOW,
    )
    incomplete = await build(forms, form)
    assert "save" not in incomplete.state.actions
    assert "reset_days" in incomplete.state.actions
    form = await edits.select(form.id, 100, form.revision, 3, PeriodField.QUOTA, now=NOW)
    prompt = await build(forms, form)
    assert set(prompt.state.actions) == {"review", "unlimited"}
    assert "Full <literal> tariff" in prompt.body.text
    assert "объём трафика" in prompt.body.text


async def test_form_rejects_wrong_revision_and_saved_phase(feature):
    _, forms, edits, _, origin = feature
    form = await edits.begin(origin, "example", 1, 1, now=NOW)
    stale = InputFormParams(form_id=form.id, revision=form.revision + 1)
    with pytest.raises(PeriodEditUnavailable):
        await forms.build(form, stale)
    saved = replace(form, phase="saved")
    current = InputFormParams(form_id=form.id, revision=form.revision)
    with pytest.raises(PeriodEditUnavailable):
        await forms.build(saved, current)


async def test_list_new_action_and_details_use_current_parent_revision_and_disabled_terms(feature):
    browser, _, _, drafts, _ = feature
    terms = PeriodTerms(days=45, price_minor=9250, quota_bytes=None)
    await drafts.add_period(
        "example", "independent", terms, expected_revision=1, enabled=False, now=NOW
    )
    directory = await browser.directory(PeriodListParams(key="example"), back=True)
    assert directory.state.route == PERIODS
    assert directory.state.actions["new"] == {"revision": 2}
    assert "выключен" in directory.buttons[1][0].label
    assert directory.state.actions["period_0"]["period_key"] == "independent"
    card = await browser.details(
        PeriodParams(key="example", period_key="independent", revision=1), back=True
    )
    assert card.state.params["revision"] == 2
    assert "92,5 ₽" in card.body.text
    assert "Безлимит" in card.body.text
    assert "Full <literal> tariff" in card.body.text


def test_integer_display_does_not_round_money_through_float_or_show_positive_quota_as_zero():
    assert decimal_ratio(10025, 100, 2) == "100,25"
    assert decimal_ratio(10000, 100, 2) == "100"
    assert decimal_ratio(1, GIB, 9) == "0," + "0" * 8 + "1"
