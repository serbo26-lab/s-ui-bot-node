"""Formatting survives SQL reads, delivery fallback and long-message boundaries."""

from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.methods import SendRichMessage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import split
from sui_bot.telegram.content import send_document, send_text


def test_splitting_preserves_all_text_and_nested_utf16_ranges():
    text = "🌐" * 3000
    value = RichText(
        text,
        (Entity("italic", 0, 6000), Entity("bold", 4094, 6), Entity("code", 5998, 2)),
    )
    chunks = split(value)
    assert "".join(chunk.text for chunk in chunks) == text
    assert [utf16_length(chunk.text) for chunk in chunks] == [4096, 1904]
    assert chunks[0].entities[1] == Entity("bold", 4094, 2)
    assert chunks[1].entities[1] == Entity("bold", 0, 4)
    assert chunks[1].entities[-1] == Entity("code", 1902, 2)


def test_custom_emoji_is_moved_whole_to_the_next_chunk():
    value = RichText(
        "x" * 4095 + "🙂!",
        (Entity("custom_emoji", 4095, 2, {"custom_emoji_id": "synthetic-id"}),),
    )
    chunks = split(value)
    assert chunks[0].text == "x" * 4095
    assert chunks[1].text == "🙂!"
    assert chunks[1].entities[0].offset == 0
    assert chunks[1].entities[0].attributes == {"custom_emoji_id": "synthetic-id"}


@pytest.mark.parametrize("limit", [0, -1, 1])
def test_invalid_or_too_small_chunks_fail_without_unicode_damage(limit):
    value = RichText("🌐")
    with pytest.raises(ValueError):
        split(value, limit)


def test_custom_emoji_larger_than_one_chunk_is_not_partially_sent():
    value = RichText("ab", (Entity("custom_emoji", 0, 2, {"custom_emoji_id": "id"}),))
    with pytest.raises(ValueError, match="custom emoji"):
        split(value, 1)


async def test_plain_documents_use_native_rich_blocks():
    bot = AsyncMock(spec=Bot)
    await send_document(bot, 1, RichText("Heading"), RichText("Body"), actions=(("Back", "back"),))
    payload = bot.send_rich_message.await_args.kwargs["rich_message"]
    assert payload.blocks[0].text.text == "Heading"
    assert payload.blocks[1].text == "Body"
    assert payload.blocks[-1].buttons[0].callback_data == "back"
    bot.send_message.assert_not_awaited()


async def test_rich_rejection_keeps_the_complete_ordinary_document_and_actions():
    bot = AsyncMock(spec=Bot)
    bot.send_rich_message.side_effect = TelegramBadRequest(
        method=SendRichMessage(chat_id=1, rich_message={"blocks": []}), message="not supported"
    )
    await send_document(bot, 1, RichText("Heading"), RichText("Body"), actions=(("Back", "back"),))
    call = bot.send_message.await_args
    assert call.args[1] == "Heading\n\nBody"
    assert call.kwargs["entities"][0].type == "bold"
    assert call.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "back"


async def test_native_transport_timeout_does_not_send_a_duplicate_fallback():
    bot = AsyncMock(spec=Bot)
    bot.send_rich_message.side_effect = TelegramNetworkError(
        method=SendRichMessage(chat_id=1, rich_message={"blocks": []}), message="unknown outcome"
    )
    title, body = RichText("Heading"), RichText("Body")
    with pytest.raises(TelegramNetworkError):
        await send_document(bot, 1, title, body)
    bot.send_message.assert_not_awaited()


async def test_formatted_content_keeps_links_quotes_code_language_and_native_metadata():
    bot = AsyncMock(spec=Bot)
    body = RichText(
        "🌐 Link\ncode",
        (
            Entity("text_link", 3, 4, {"url": "https://example.test/guide"}),
            Entity("pre", 8, 4, {"language": "python"}),
            Entity("blockquote", 0, 7),
        ),
    )
    await send_document(bot, 1, RichText("Title"), body, actions=(("Back", "back"),))
    call = bot.send_message.await_args
    assert call.args[1] == "Title\n\n🌐 Link\ncode"
    values = [entity.model_dump(exclude_none=True) for entity in call.kwargs["entities"]]
    assert values[1] == {
        "type": "text_link",
        "offset": 10,
        "length": 4,
        "url": "https://example.test/guide",
    }
    assert values[2]["language"] == "python"
    assert values[3]["type"] == "blockquote"
    assert call.kwargs["parse_mode"] is None
    bot.send_rich_message.assert_not_awaited()


async def test_formatted_title_is_preserved_without_inventing_extra_entities():
    bot = AsyncMock(spec=Bot)
    title = RichText("Title", (Entity("italic", 0, 5),))
    await send_document(bot, 1, title, RichText("Body"))
    assert [entity.type for entity in bot.send_message.await_args.kwargs["entities"]] == ["italic"]


async def test_long_formatted_content_is_complete_with_actions_only_on_the_last_chunk():
    bot = AsyncMock(spec=Bot)
    value = RichText("x" * 9000, (Entity("bold", 0, 9000),))
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Back", callback_data="back")]]
    )
    await send_text(bot, 1, value, reply_markup=markup)
    calls = bot.send_message.await_args_list
    assert "".join(call.args[1] for call in calls) == value.text
    assert calls[0].kwargs["reply_markup"] is None
    assert calls[-1].kwargs["reply_markup"] == markup
    assert [call.kwargs["entities"][0].length for call in calls] == [4096, 4096, 808]


@pytest.mark.parametrize("title,body", [("", "Body"), ("Heading", ""), ("", "")])
async def test_deliberately_empty_parts_are_not_reseeded_or_replaced(title, body):
    bot = AsyncMock(spec=Bot)
    await send_document(bot, 1, RichText(title), RichText(body))
    if title or body:
        payload = bot.send_rich_message.await_args.kwargs["rich_message"]
        assert len(payload.blocks) == 1
    else:
        bot.send_rich_message.assert_not_awaited()
        bot.send_message.assert_not_awaited()
        assert split(RichText("")) == ()


async def test_plain_long_documents_also_use_bounded_delivery():
    bot = AsyncMock(spec=Bot)
    await send_document(bot, 1, RichText(""), RichText("x" * 5000))
    assert bot.send_message.await_count == 2
    bot.send_rich_message.assert_not_awaited()


async def test_profile_fallback_keeps_details_and_masked_url_without_preview():
    bot = AsyncMock(spec=Bot)
    bot.send_rich_message.side_effect = TelegramBadRequest(
        method=SendRichMessage(chat_id=1, rich_message={"blocks": []}), message="unsupported"
    )
    url = "https://example.test/sub"
    value = RichText(url, (Entity("spoiler", 0, len(url)),))
    await send_document(
        bot, 1, RichText("Profile"), value, details=(RichText("History"), RichText("One order"))
    )
    call = bot.send_message.await_args
    assert call.args[1] == "Profile\n\n" + url + "\n\nHistory\n\nOne order"
    assert call.kwargs["link_preview_options"].is_disabled
    assert [e.type for e in call.kwargs["entities"]] == ["bold", "spoiler", "bold"]


async def test_rejected_link_details_keep_ordinary_urls_hidden_on_edit():
    from sui_bot.telegram.content import LinkDetails, edit_document
    from sui_bot.telegram.links import copyable_address

    bot = AsyncMock(spec=Bot)
    rejected = TelegramBadRequest(
        method=SendRichMessage(chat_id=1, rich_message={"blocks": []}), message="unsupported"
    )
    bot.edit_message_text.side_effect = [rejected, rejected]
    details = LinkDetails(RichText("Addresses"), copyable_address("https://example.test/abc"))
    with pytest.raises(TelegramBadRequest):
        await edit_document(bot, 1, 2, RichText("Connect"), RichText("Choose"), details=details)
    ordinary = bot.edit_message_text.await_args.kwargs
    assert ordinary["link_preview_options"].is_disabled
    assert [e.type for e in ordinary["entities"]] == ["bold", "bold", "spoiler"]
