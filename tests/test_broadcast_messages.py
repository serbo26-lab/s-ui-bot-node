"""The actual outgoing message plan, not an independently formatted approximation, is previewed."""

import json

import pytest
from aiogram.types import Message, MessageEntity, PhotoSize

from sui_bot.broadcasts.messages import BroadcastBody, UrlButton, parse_buttons
from sui_bot.content.models import Entity, RichText, utf16_length
from sui_bot.telegram.broadcasts.messages import capture, plan
from sui_bot.telegram.delivery.requests import thaw
from tests.test_broadcast_audiences import NOW


def incoming(**fields):
    return Message(message_id=7, date=NOW, chat={"id": 42, "type": "private"}, **fields)


def test_native_text_entities_and_url_button_rows_are_identical_for_preview_and_delivery():
    value = RichText("A 😀 formatted example", (Entity("bold", 2, 2),))
    source = incoming(
        text=value.text, entities=[MessageEntity(**entity.to_dict()) for entity in value.entities]
    )
    body = capture(source)
    buttons = parse_buttons(
        "Open | https://example.test/page\nChat | tg://resolve?domain=example\nInfo | http://example.test"
    )
    preview = plan(42, body, buttons)
    outgoing = plan(43, body, buttons)
    first, other = json.loads(preview[0][1]), json.loads(outgoing[0][1])
    assert first.pop("chat_id") == 42
    assert other.pop("chat_id") == 43
    assert first == other
    assert first["text"] == value.text
    actual_entities = [
        MessageEntity.model_validate(entity).model_dump(mode="json", exclude_none=True)
        for entity in first["entities"]
    ]
    assert actual_entities == [entity.to_dict() for entity in value.entities]
    assert first["parse_mode"] is None
    assert [len(row) for row in first["reply_markup"]["inline_keyboard"]] == [1, 1, 1]
    assert all(
        "callback_data" not in row[0] or row[0]["callback_data"] is None
        for row in first["reply_markup"]["inline_keyboard"]
    )


def test_photo_uses_existing_largest_reference_and_preserves_a_long_native_caption():
    caption = RichText("😀 " * 500, (Entity("italic", 0, 1500),))
    photo = capture(
        incoming(
            photo=[
                PhotoSize(file_id="small-reference", file_unique_id="small", width=10, height=10),
                PhotoSize(file_id="large-reference", file_unique_id="large", width=100, height=100),
            ],
            caption=caption.text,
            caption_entities=[MessageEntity(**value.to_dict()) for value in caption.entities],
        )
    )
    requests = plan(42, photo, (UrlButton("Open", "https://example.test"),))
    values = [thaw(name, payload, 42) for name, payload in requests]
    assert requests[0][0] == "sendPhoto"
    assert values[0].photo == "large-reference"
    assert values[0].reply_markup is None
    assert requests[-1][0] == "sendMessage"
    reconstructed = (values[0].caption or "") + "".join(value.text for value in values[1:])
    assert reconstructed == caption.text
    formatted_units = sum(value.length for value in values[0].caption_entities)
    formatted_units += sum(entity.length for value in values[1:] for entity in value.entities)
    assert formatted_units == 1500
    assert values[-1].reply_markup.inline_keyboard[0][0].text == "Open"
    assert utf16_length(values[0].caption) <= 1024


def test_photo_without_caption_is_allowed_but_empty_text_and_untrusted_media_paths_are_rejected():
    assert plan(42, BroadcastBody(RichText(""), "photo-reference"), ())[0][0] == "sendPhoto"
    with pytest.raises(ValueError):
        BroadcastBody(RichText("  "))
    with pytest.raises(ValueError):
        BroadcastBody(RichText("x" * 32769))
    with pytest.raises(ValueError):
        BroadcastBody(RichText(""), "https://example.test/photo.png")


@pytest.mark.parametrize(
    "fields",
    [
        {"text": "Example", "media_group_id": "album"},
        {"document": {"file_id": "document-reference", "file_unique_id": "document"}},
        {},
    ],
)
def test_unsupported_content_cannot_silently_replace_a_broadcast_with_a_partial_payload(fields):
    message = incoming(**fields)
    with pytest.raises(ValueError):
        capture(message)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "No separator",
        " | https://example.test",
        "Open | https://",
        "Open | tg://",
        "Open | javascript:example",
        "Open | https://user:pass@example.test",
        "\n".join("Open | https://example.test" for _ in range(9)),
    ],
)
def test_invalid_button_input_is_rejected_as_a_whole(value):
    with pytest.raises(ValueError):
        parse_buttons(value)
