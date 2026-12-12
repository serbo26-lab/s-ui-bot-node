"""Rich blocks and ordinary media retain the same text, entities and file references."""

from datetime import UTC, datetime

import pytest
from aiogram.types import RichTextCustomEmoji

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.content.splitting import fragment
from sui_bot.telegram.media import attachment_methods, rich_attachment
from sui_bot.telegram.native_text import blocks, inline


def plain(node):
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(plain(item) for item in node)
    if isinstance(node, RichTextCustomEmoji):
        return node.alternative_text
    if getattr(node, "text", None) is not None:
        return plain(node.text)
    return plain(node.blocks)


@pytest.mark.parametrize(
    "kind", ["bold", "italic", "underline", "strikethrough", "spoiler", "code"]
)
def test_native_inline_styles_keep_original_text_and_style(kind):
    value = RichText("🌐 Link", (Entity(kind, 3, 4),))
    native = inline(value)
    assert plain(native) == value.text
    assert native[1].type == kind
    assert native[1].text == "Link"


def test_overlapping_styles_are_split_on_utf16_boundaries_without_losing_either():
    value = RichText("🌐 abcd", (Entity("bold", 3, 3), Entity("italic", 4, 3)))
    native = inline(value)
    assert plain(native) == value.text
    assert native[1].type == "bold"
    assert native[2].type == "bold"
    assert native[2].text.type == "italic"
    assert native[3].type == "italic"


@pytest.mark.parametrize(
    "kind,text,attribute",
    [
        ("url", "https://example.test/guide", "url"),
        ("email", "owner@example.test", "email_address"),
        ("phone_number", "+000 000", "phone_number"),
    ],
)
def test_automatic_link_entities_retain_the_original_target_for_every_segment(
    kind, text, attribute
):
    value = RichText(text, (Entity(kind, 0, utf16_length(text)), Entity("bold", 0, 1)))
    native = inline(value)
    assert plain(native) == text
    for node in native:
        candidate = node.text if node.type == "bold" else node
        assert getattr(candidate, attribute) == text


def test_explicit_links_mentions_and_dates_keep_all_native_metadata():
    target = "https://example.test/target"
    link = inline(RichText("Link", (Entity("text_link", 0, 4, {"url": target}),)))
    assert link[0].url == target
    user = {"id": 42, "is_bot": False, "first_name": "Example"}
    mention = inline(RichText("Name", (Entity("text_mention", 0, 4, {"user": user}),)))
    assert mention[0].user.id == 42
    assert plain(mention) == "Name"
    epoch = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    date = inline(
        RichText(
            "Date",
            (Entity("date_time", 0, 4, {"unix_time": epoch, "date_time_format": "dateShort"}),),
        )
    )
    assert date[0].unix_time == epoch
    assert date[0].date_time_format == "dateShort"


@pytest.mark.parametrize("reverse", [True, False])
def test_custom_emoji_is_an_indivisible_leaf_with_surrounding_formatting(reverse):
    entities = [
        Entity("custom_emoji", 0, 2, {"custom_emoji_id": "fixture-emoji"}),
        Entity("bold", 0, 2),
    ]
    if reverse:
        entities.reverse()
    native = inline(RichText("🌐", tuple(entities)))
    assert native[0].type == "bold"
    assert native[0].text.custom_emoji_id == "fixture-emoji"
    assert plain(native) == "🌐"


def test_split_custom_emoji_and_unsupported_or_malformed_entities_request_full_fallback():
    split_emoji = RichText(
        "ab", (Entity("custom_emoji", 0, 2, {"custom_emoji_id": "fixture"}), Entity("bold", 1, 1))
    )
    assert inline(split_emoji) is None
    unknown = RichText("text", (Entity("future_entity", 0, 4, {"future": "retained"}),))
    assert inline(unknown) is None
    assert blocks(unknown) is None
    assert inline(RichText("text", (Entity("text_link", 0, 4),))) is None
    assert inline(RichText("text", (Entity("text_mention", 0, 4, {"user": {}}),))) is None


def test_future_metadata_on_known_entities_is_not_silently_discarded():
    value = RichText("text", (Entity("bold", 0, 4, {"future_attribute": "retained"}),))
    assert inline(value) is None
    assert blocks(value) is None
    item = Attachment("photo", "fixture-file", value)
    assert rich_attachment(item) is None
    ordinary = attachment_methods(42, item)
    assert ordinary[0].caption_entities[0].model_dump()["future_attribute"] == "retained"
    quote = RichText("text", (Entity("blockquote", 0, 4, {"future_attribute": "retained"}),))
    assert blocks(quote) is None


def test_quotes_and_code_blocks_preserve_original_order_ranges_and_language():
    value = RichText(
        "Before\nquoted\ncode\nAfter",
        (
            Entity("blockquote", 7, 6),
            Entity("text_link", 7, 6, {"url": "https://example.test/quote"}),
            Entity("pre", 14, 4, {"language": "python"}),
        ),
    )
    native = blocks(value)
    assert plain(native) == value.text
    quote = next(item for item in native if item.type == "blockquote")
    assert quote.blocks[0].text[0].url == "https://example.test/quote"
    code = next(item for item in native if item.type == "pre")
    assert code.text == "code"
    assert code.language == "python"
    assert blocks(RichText("")) == []


def test_quote_can_contain_a_code_block_and_expanded_quotes_keep_their_kind():
    value = RichText(
        "code", (Entity("pre", 0, 4, {"language": "python"}), Entity("blockquote", 0, 4))
    )
    native = blocks(value)
    assert native[0].blocks[0].type == "pre"
    assert native[0].blocks[0].language == "python"
    expanded = blocks(RichText("quote", (Entity("expandable_blockquote", 0, 5),)))
    assert expanded[0].type == "expandable_blockquote"
    assert plain(expanded) == "quote"


def test_crossing_block_ranges_and_excessive_nesting_never_drop_content_silently():
    crossing = RichText("abcdef", (Entity("blockquote", 0, 4), Entity("pre", 2, 4)))
    assert blocks(crossing) is None
    nested = RichText("text", tuple(Entity("blockquote", 0, 4) for _ in range(18)))
    assert blocks(nested) is None


def test_fragment_preserves_attributes_and_refuses_surrogate_or_custom_emoji_splits():
    value = RichText("🌐 Link", (Entity("text_link", 3, 4, {"url": "https://example.test/guide"}),))
    clipped = fragment(value, 3, 7)
    assert clipped == RichText(
        "Link", (Entity("text_link", 0, 4, {"url": "https://example.test/guide"}),)
    )
    with pytest.raises(ValueError):
        fragment(value, 0, 1)
    with pytest.raises(ValueError):
        fragment(value, True, 7)
    emoji = RichText("ab", (Entity("custom_emoji", 0, 2, {"custom_emoji_id": "fixture"}),))
    with pytest.raises(ValueError):
        fragment(emoji, 0, 1)


@pytest.mark.parametrize(
    "kind,field",
    [
        ("photo", "photo"),
        ("document", "document"),
        ("video", "video"),
        ("audio", "audio"),
        ("voice", "voice_note"),
    ],
)
def test_rich_media_uses_real_attachment_blocks_with_original_caption_and_file_reference(
    kind, field
):
    caption = RichText("🌐 Caption", (Entity("bold", 3, 7),))
    item = Attachment(kind, "fixture-file", caption)
    native = rich_attachment(item)
    assert getattr(native[0], field).media == "fixture-file"
    assert plain(native[0].caption.text) == caption.text
    assert native[0].caption.text[1].type == "bold"
    ordinary = attachment_methods(42, item)
    assert len(ordinary) == 1
    method = ordinary[0]
    assert method.caption == caption.text
    assert method.caption_entities[0].offset == 3
    assert method.parse_mode is None


def test_block_caption_and_unknown_caption_have_explicit_lossless_paths():
    code = RichText("code", (Entity("pre", 0, 4, {"language": "python"}),))
    native = rich_attachment(Attachment("photo", "fixture-file", code))
    assert native[0].caption is None
    assert native[1].type == "pre"
    assert native[1].language == "python"
    unknown = RichText("text", (Entity("future_entity", 0, 4),))
    assert rich_attachment(Attachment("photo", "fixture-file", unknown)) is None
    assert (
        attachment_methods(42, Attachment("photo", "fixture-file", unknown))[0]
        .caption_entities[0]
        .type
        == "future_entity"
    )
    empty = Attachment("photo", "fixture-file", RichText(""))
    assert rich_attachment(empty)[0].caption is None
    assert attachment_methods(42, empty)[0].caption is None


def test_ordinary_media_plan_retains_long_historical_caption_and_formats_every_continuation():
    caption = RichText("🌐" * 3000, (Entity("bold", 0, 6000),))
    methods = attachment_methods(42, Attachment("document", "fixture-file", caption))
    assert utf16_length(methods[0].caption) == 1024
    assert len(methods) == 3
    assert methods[0].caption + "".join(method.text for method in methods[1:]) == caption.text
    assert (
        sum(
            method.caption_entities[0].length if index == 0 else method.entities[0].length
            for index, method in enumerate(methods)
        )
        == 6000
    )
    assert all(utf16_length(method.text) <= 4096 for method in methods[1:])
