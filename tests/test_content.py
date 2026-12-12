"""Formatting and seed behavior must survive realistic editing and restarts."""

import asyncio
from pathlib import Path

import pytest

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.rendering import render
from sui_bot.content.repository import ContentConflict, ContentRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate


def test_variables_preserve_emoji_and_nested_native_formatting() -> None:
    text = "🌐 Hello {name}! Your {plan}."
    start = utf16_length("🌐 Hello ")
    template = RichText(
        text, (Entity("bold", start, len("{name}")), Entity("italic", 0, utf16_length(text)))
    )
    result = render(template, {"name": "👩‍💻 Alice", "plan": "<Family & friends>"})
    assert result.text == "🌐 Hello 👩‍💻 Alice! Your <Family & friends>."
    assert result.entities[0].length == utf16_length("👩‍💻 Alice")
    assert result.entities[1].length == utf16_length(result.text)


def test_entities_preserve_all_additional_metadata() -> None:
    value = {
        "type": "text_mention",
        "offset": 0,
        "length": 1,
        "user": {"id": 123, "is_bot": False, "first_name": "Test"},
    }
    assert Entity.from_dict(value).to_dict() == value


def test_formatted_variables_keep_native_metadata_and_template_styles_at_every_occurrence():
    source = "🌐 {user} / {user} {label}"
    template = RichText(source, (Entity("bold", 0, utf16_length(source)),))
    user = RichText("42", (Entity("text_link", 0, 2, {"url": "tg://user?id=42"}),))
    result = render(template, {"user": user, "label": "<plain>"})
    assert result.text == "🌐 42 / 42 <plain>"
    assert result.entities == (
        Entity("bold", 0, utf16_length(result.text)),
        Entity("text_link", 3, 2, {"url": "tg://user?id=42"}),
        Entity("text_link", 8, 2, {"url": "tg://user?id=42"}),
    )


def test_rich_variable_text_is_not_interpreted_as_another_template():
    variable = RichText("{other} 🌐", (Entity("italic", 8, 2),))
    result = render(RichText("{value}"), {"value": variable, "other": "not substituted"})
    assert result == variable


def test_invalid_entity_and_incomplete_variable_formatting_are_rejected() -> None:
    broken_entity = Entity("bold", 1, 1)
    with pytest.raises(ValueError, match="surrogate"):
        RichText("🌐", (broken_entity,))
    missing_variable = RichText("Hello {name}")
    with pytest.raises(ValueError, match="Missing"):
        render(missing_variable, {})
    broken_formatting = RichText("{name}", (Entity("bold", 1, 2),))
    with pytest.raises(ValueError, match="boundary"):
        render(broken_formatting, {"name": "Alice"})


async def repository(path: Path) -> ContentRepository:
    database = Database(path)
    await migrate(database)
    return ContentRepository(database)


async def test_restart_and_seeding_keep_empty_and_deleted_values(tmp_path: Path) -> None:
    path = tmp_path / "content.sqlite"
    store = await repository(path)
    await store.seed({"empty": RichText("default"), "deleted": RichText("old")})
    await store.update("empty", RichText(""), expected_revision=1)
    await store.delete("deleted", expected_revision=1)
    reopened = await repository(path)
    await reopened.seed(
        {
            "empty": RichText("new default"),
            "deleted": RichText("resurrect"),
            "new": RichText("new key"),
        }
    )
    assert (await reopened.get("empty")).text == ""
    assert (await reopened.get("new")).text == "new key"
    with pytest.raises(KeyError):
        await reopened.get("deleted")


async def test_concurrent_edit_keeps_one_winner(tmp_path: Path) -> None:
    store = await repository(tmp_path / "content.sqlite")
    await store.seed({"key": RichText("before")})
    results = await asyncio.gather(
        store.update("key", RichText("a"), 1),
        store.update("key", RichText("b"), 1),
        return_exceptions=True,
    )
    assert results.count(2) == 1
    assert sum(isinstance(result, ContentConflict) for result in results) == 1
    assert (await store.get("key")).text in {"a", "b"}


async def test_transaction_failure_rolls_back_and_unknown_schema_is_rejected(
    tmp_path: Path,
) -> None:
    database = Database(tmp_path / "content.sqlite")
    await migrate(database)

    async def failed_transaction() -> None:
        async with database.transaction() as connection:
            await connection.execute("INSERT INTO content(key,text) VALUES('rolled_back','test')")
            raise RuntimeError("fixture")

    with pytest.raises(RuntimeError, match="fixture"):
        await failed_transaction()
    store = ContentRepository(database)
    with pytest.raises(KeyError):
        await store.get("rolled_back")
    async with database.transaction() as connection:
        await connection.execute("UPDATE schema_migrations SET checksum='changed'")
    with pytest.raises(RuntimeError, match="checksum"):
        await migrate(database)


async def test_deleted_or_stale_editor_cannot_overwrite(tmp_path: Path) -> None:
    store = await repository(tmp_path / "content.sqlite")
    await store.seed({"key": RichText("original")})
    await store.delete("key", 1)
    with pytest.raises(ContentConflict):
        await store.delete("key", 1)
    with pytest.raises(ContentConflict):
        await store.update("key", RichText("resurrect"), 2)
