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
