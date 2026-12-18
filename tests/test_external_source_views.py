"""Source screens use real SQL content and retain opaque bounded navigation."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from sui_bot.catalog.models import OfferMetadata
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.repository import ContentRepository
from sui_bot.external_sources import models
from sui_bot.external_sources.edit_models import Request
from sui_bot.external_sources.impact import Candidate
from sui_bot.external_sources.models import Definition, SourceUnavailable
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.external_sources.params import PageParams
from sui_bot.telegram.external_sources.views import SourceViews
from sui_bot.telegram.proxies.views import pages as proxy_pages
from sui_bot.telegram.screens import ScreenPublisher
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_external_source_catalog import input_value
from tests.test_external_source_forms import NOW, add_preview
from tests.test_external_source_forms import editor as editor
from tests.test_external_source_input import VLESS


@pytest.fixture
async def screens(editor):
    _, catalog, _, _ = editor
    raw = json.loads(
        (Path(__file__).parents[1] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    content = ContentRepository(catalog.database)
    await content.seed({key: RichText(value["text"]) for key, value in raw.items()})
    audience = SimpleNamespace(read=AsyncMock(return_value=(Candidate(10, "sample"),)))
    return SourceViews(catalog, SqlCopy(content), audience), audience


async def test_directory_and_detail_paginate_without_rendering_keys_or_native_url(screens, editor):
    views, _ = screens
    _, catalog, _, _ = editor
    identifiers = []
    for index in range(9):
        identifiers.append(
            await catalog.add(input_value(f"Source {index}"), revision=index + 1, now=NOW)
        )
    first = await views.directory(PageParams(), back=True)
    second = await views.directory(PageParams(page=1), back=True)
    assert len([key for key in first.state.actions if key.startswith("entry_")]) == 8
    assert second.state.actions["entry_0"] == {"identifier": identifiers[-1]}
    assert "previous" in second.state.actions
    assert "next" not in second.state.actions
    detail = await views.detail(identifiers[0], back=True)
    for screen in (first, second, detail):
        assert VLESS not in screen.body.text
        assert utf16_length(screen.body.text) < 4096
        markup = ScreenPublisher.markup(screen, "a" * 24)
        assert all(
            not button.url and len(button.callback_data.encode()) <= 64
            for row in markup.inline_keyboard
            for button in row
        )


async def test_add_preview_uses_sql_copy_and_does_not_read_panel_for_unassigned_source(
    screens, editor
):
    views, audience = screens
    form = await add_preview(editor)
    screen = await views.form(form)
    assert "save" in screen.state.actions
    assert "Число активных подписок: 0" in screen.body.text
    assert "Нигде" in screen.body.text
    assert VLESS not in screen.body.text
    audience.read.assert_not_awaited()
    copy = views.copy.content
    snapshot = await copy.snapshot("source.preview")
    await copy.update(
        "source.preview", RichText("Changed {name}", (Entity("bold", 0, 7),)), snapshot.revision
    )
    changed = await views.form(form)
    assert changed.body.text == "Changed Example"
    assert changed.body.entities == (Entity("bold", 0, 7),)
    await copy.seed({"source.preview": RichText("Overwritten")})
    assert (await views.form(form)).body == changed.body


async def test_assignment_pages_keep_exact_tariff_keys_and_staged_checkboxes(screens, editor):
    views, _ = screens
    edits, catalog, origin, _ = editor
    for index in range(12):
        await CatalogDrafts(catalog.database).create(
            f"plan_{index:02d}", OfferMetadata(title=f"Tariff {index}"), now=NOW
        )
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    form = await edits.begin(
        origin, Request(action="assignment", revision=2, target=identifier), 1, now=NOW
    )
    second = await views.form(form, page=1)
    assert second.state.actions["offer_0"] == {"key": "plan_08", "page": 1}
    form = await edits.choose(form.id, 100, form.revision, 2, "offer", key="plan_08", now=NOW)
    selected = await views.form(form, page=1)
    assert any(button.label == "☑ Tariff 8" for row in selected.buttons for button in row)
    assert (await catalog.get(identifier)).value.assignment.offer_keys == ()


async def test_unavailable_audience_hides_confirmation_instead_of_claiming_zero(screens, editor):
    views, audience = screens
    edits, catalog, origin, _ = editor
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    await catalog.edit(
        identifier,
        Definition(**input_value().model_dump(), assignment=models.Assignment(trial=True)),
        revision=2,
        now=NOW,
    )
    form = await edits.begin(
        origin, Request(action="enabled", revision=3, target=identifier), 1, now=NOW
    )
    audience.read.side_effect = SourceUnavailable()
    screen = await views.form(form)
    assert "save" not in screen.state.actions
    assert "Не удалось получить" in screen.body.text
    assert "Число активных подписок: 0" not in screen.body.text


async def test_aggregate_capacity_is_visible_before_confirmation(screens, editor, monkeypatch):
    views, _ = screens
    edits, catalog, origin, _ = editor
    identifier = await catalog.add(input_value(), revision=1, now=NOW)
    form = await edits.begin(
        origin, Request(action="assignment", revision=2, target=identifier), 1, now=NOW
    )
    form = await edits.choose(form.id, 100, form.revision, 2, "trial", now=NOW)
    form = await edits.choose(form.id, 100, form.revision, 3, "review", now=NOW)
    monkeypatch.setattr(models, "MAX_ASSIGNED_LINKS", 0)
    screen = await views.form(form)
    assert "save" not in screen.state.actions
    assert "превышает" in screen.body.text
    assert not (await catalog.get(identifier)).value.assignment.trial


async def test_existing_proxy_pagination_retains_its_contract_through_shared_controls(screens):
    views, _ = screens
    actions, rows = {}, []
    await proxy_pages(views.copy, 1, 3, actions, rows)
    assert actions == {"previous": {"page": 0}, "next": {"page": 2}}
    assert [button.action for button in rows[0]] == ["previous", "next"]
