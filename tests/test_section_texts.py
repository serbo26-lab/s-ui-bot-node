"""Section editing retains facts and formatting without copying an actual user's data."""

import pytest
from aiogram.types import MessageEntity

from sui_bot.content.models import RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.content.templates import TEMPLATES
from sui_bot.telegram.copy import SqlCopy
from sui_bot.telegram.texts.views import TextViews


async def test_every_enabled_slot_has_help_and_safe_examples(admin):
    content = ContentRepository(admin.database)
    views = TextViews(admin.bot, content, SqlCopy(content))
    for key, spec in TEMPLATES.items():
        if not spec.group:
            continue
        assert (await content.get("texts.slot." + key)).text
        assert (await content.get(spec.input_prompt)).text
        result = await views.render(await content.get(key), key)
        assert "{" not in result.text
        for invalid in ("", "{other}", "x" * (spec.limit + 1)):
            with pytest.raises(ValueError):
                spec.validate(RichText(invalid))
        if spec.variables:
            with pytest.raises(ValueError):
                spec.validate(RichText("Missing information"))
            repeated = RichText((await content.get(key)).text * 2)
            with pytest.raises(ValueError):
                spec.validate(repeated)


async def test_native_preview_confirm_context_and_reopen(admin):
    await admin.text("/admin")
    await admin.click("interface")
    await admin.click("texts")
    await admin.click("group_subscriptions")
    key = "access.none"
    content = ContentRepository(admin.database)
    old = await content.get(key)
    await admin.click("slot_" + str(tuple(TEMPLATES).index(key)))
    await admin.click("edit")
    await admin.text("🚀 Start", entities=[MessageEntity(type="bold", offset=3, length=5)])
    assert await content.get(key) == old
    await admin.click("save")
    assert (await content.get(key)).entities[0].offset == 3
    await admin.click("back")
    assert (await admin.view()).state.params["group"] == "subscriptions"
    await admin.click("back")
    assert "group_results" in (await admin.view()).state.actions


async def test_subscription_edit_previews_unit_change_before_save(admin):
    content = ContentRepository(admin.database)
    key = "access.body"
    original = await content.get(key)
    await admin.text("/admin")
    await admin.click("interface")
    await admin.click("texts")
    await admin.click("group_subscriptions")
    await admin.click("slot_" + str(tuple(TEMPLATES).index(key)))
    assert "За всё время: 5 МБ" in admin.card_text(focused=True)
    await admin.click("edit")
    draft = original.text.replace("За всё время", "Использовано")
    await admin.text(draft)
    preview = admin.card_text(focused=True)
    assert "Использовано: 0,0049" in preview
    assert "Трафик: 5 МБ из 1 ГБ" in preview
    assert "без единицы" in preview
    assert (await content.get(key)) == original
    await admin.click("save")
    assert (await content.get(key)).text == draft


async def test_subscription_preview_honors_fixed_traffic_template(admin):
    content = ContentRepository(admin.database)
    views = TextViews(admin.bot, content, SqlCopy(content))
    body = await content.get("access.body")
    await content.update("access.traffic.finite", RichText("Использовано: {used} из {limit}"), 1)
    shown, _, _, raw, notice = await views.display(body, 0, False, slot="access.body")
    assert not raw
    assert "Использовано: 0,0049 из 1" in shown.text
    assert "За всё время: 5 МБ" in shown.text
    assert "без единицы" in notice.text
    assert (await content.get("access.traffic.finite")).text == "Использовано: {used} из {limit}"


async def test_custom_examples_and_formatting_only_edits_survive_preview(admin):
    content = ContentRepository(admin.database)
    views = TextViews(admin.bot, content, SqlCopy(content))
    body = await content.get("access.body")
    formatted = RichText(body.text)
    preview = await views.render(formatted, "access.body")
    assert "За всё время: 5 МБ" in preview.text
    await content.update("texts.section.sample.lifetime", RichText("Special value"), 1)
    await content.update("texts.section.sample.traffic", RichText("Separate line"), 1)
    custom = await views.render(formatted, "access.body")
    assert "За всё время: Special value" in custom.text
    assert "Separate line" in custom.text
    assert (await content.get("access.body")) == body
