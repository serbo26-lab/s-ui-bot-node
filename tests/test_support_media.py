"""Native entities, opaque file references and legacy/new album compatibility."""

import json
from datetime import UTC, datetime

import pytest
from aiogram.types import (
    Animation,
    Audio,
    Chat,
    Document,
    LivePhoto,
    Message,
    MessageEntity,
    PhotoSize,
    Video,
    Voice,
)

from sui_bot.content.media import Attachment, InvalidAttachment
from sui_bot.content.models import Entity, RichText
from sui_bot.support.media import MediaUnavailable, album, decode_album, stored_media
from sui_bot.telegram.incoming import UnsupportedMessage, message_text, support_message

NOW = datetime(2026, 12, 12, tzinfo=UTC)
BODY = RichText("🌐 Link", (Entity("bold", 3, 4),))


def message(**fields):
    return Message(message_id=1, date=NOW, chat=Chat(id=42, type="private"), **fields)


def caption():
    return {
        "caption": BODY.text,
        "caption_entities": [MessageEntity(type="bold", offset=3, length=4)],
    }


def test_text_and_caption_preserve_whitespace_offsets_and_native_attributes():
    value = " 🌐 Link\ncode "
    entities = [
        MessageEntity(type="text_link", offset=4, length=4, url="https://example.test/guide"),
        MessageEntity(type="pre", offset=9, length=4, language="python"),
    ]
    incoming = support_message(message(text=value, entities=entities))
    assert incoming.payload.body.text == value
    assert incoming.payload.body.entities == (
        Entity("text_link", 4, 4, {"url": "https://example.test/guide"}),
        Entity("pre", 9, 4, {"language": "python"}),
    )
    assert (
        message_text(message(caption=value, caption_entities=entities), caption=True)
        == incoming.payload.body
    )
    assert incoming.payload.content_type == "text"
    assert incoming.media_group_id is None


def test_original_custom_emoji_mention_and_datetime_metadata_are_retained():
    epoch = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
    source = message(
        text="🙂 User Date",
        entities=[
            MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id="fixture-emoji"),
            MessageEntity(
                type="text_mention",
                offset=3,
                length=4,
                user={"id": 42, "is_bot": False, "first_name": "Example"},
            ),
            MessageEntity(
                type="date_time", offset=8, length=4, unix_time=epoch, date_time_format="dateShort"
            ),
        ],
    )
    result = message_text(source)
    assert result.entities[0].attributes == {"custom_emoji_id": "fixture-emoji"}
    assert result.entities[1].attributes["user"]["id"] == 42
    assert result.entities[2].attributes == {"unix_time": epoch, "date_time_format": "dateShort"}


def test_photo_selects_largest_size_without_assuming_array_order_or_downloading():
    source = message(
        photo=[
            PhotoSize(file_id="largest-photo", file_unique_id="a", width=1000, height=800),
            PhotoSize(file_id="small-photo", file_unique_id="b", width=80, height=100),
        ],
        media_group_id="synthetic-group",
        **caption(),
    )
    result = support_message(source)
    assert result.payload.file_id == "largest-photo"
    assert result.payload.body == BODY
    assert result.media_group_id == "synthetic-group"


def test_live_photo_is_not_silently_downgraded_to_its_compatibility_photo():
    source = message(
        photo=[PhotoSize(file_id="still", file_unique_id="s", width=100, height=100)],
        live_photo=LivePhoto(
            file_id="motion", file_unique_id="m", width=100, height=100, duration=1
        ),
    )
    with pytest.raises(UnsupportedMessage):
        support_message(source)


@pytest.mark.parametrize(
    "kind,attachment",
    [
        (
            "document",
            Document(
                file_id="document-reference",
                file_unique_id="d",
                file_name="fixture.pdf",
                mime_type="application/pdf",
            ),
        ),
        (
            "video",
            Video(
                file_id="video-reference",
                file_unique_id="v",
                width=100,
                height=100,
                duration=2,
                file_name="fixture.mp4",
                mime_type="video/mp4",
            ),
        ),
        (
            "audio",
            Audio(
                file_id="audio-reference",
                file_unique_id="a",
                duration=2,
                file_name="fixture.mp3",
                mime_type="audio/mpeg",
            ),
        ),
        (
            "voice",
            Voice(file_id="voice-reference", file_unique_id="v", duration=2, mime_type="audio/ogg"),
        ),
    ],
)
def test_supported_attachments_retain_file_metadata_and_native_caption(kind, attachment):
    incoming = support_message(message(**{kind: attachment}, **caption()))
    assert incoming.payload.content_type == kind
    assert incoming.payload.file_id == attachment.file_id
    assert incoming.payload.file_name == getattr(attachment, "file_name", None)
    assert incoming.payload.mime_type == attachment.mime_type
    assert incoming.payload.body == BODY
    assert attachment.file_id not in repr(incoming)


def test_absent_caption_is_empty_but_text_input_requires_actual_text():
    empty = message()
    assert message_text(empty, caption=True) == RichText("")
    with pytest.raises(ValueError):
        message_text(empty)
    with pytest.raises(UnsupportedMessage):
        support_message(empty)


def test_animation_is_not_misclassified_as_a_document():
    animation = Animation(
        file_id="animation-reference", file_unique_id="a", width=10, height=10, duration=1
    )
    source = message(
        animation=animation, document=Document(file_id="document-reference", file_unique_id="d")
    )
    with pytest.raises(UnsupportedMessage):
        support_message(source)


def test_new_album_preserves_every_caption_in_order_including_identical_captions():
    parts = (
        Attachment("photo", "first-photo", BODY),
        Attachment("video", "second-video", BODY, "fixture.mp4", "video/mp4"),
    )
    payload = album(parts)
    assert payload.body == RichText(
        "🌐 Link\n🌐 Link", (Entity("bold", 3, 4), Entity("bold", 11, 4))
    )
    assert payload.content_type == "album"
    assert json.loads(payload.file_id)["version"] == 2
    assert stored_media("album", payload.body, payload.file_id) == list(parts)
    assert "first-photo" not in repr(parts[0])


@pytest.mark.parametrize("wrapper", [True, False])
def test_legacy_media_group_object_and_array_keep_original_order_and_available_caption(wrapper):
    items = [
        {"type": "photo", "file_id": "second-in-source"},
        {"type": "video", "file_id": "first-in-source"},
    ]
    raw = json.dumps({"items": items} if wrapper else items)
    result = stored_media("media_group", BODY, raw)
    assert [item.file_id for item in result] == ["second-in-source", "first-in-source"]
    assert result[0].caption == BODY
    assert result[1].caption == RichText("")
    assert [item.kind for item in result] == ["photo", "video"]


@pytest.mark.parametrize("kind", ["photo", "document", "video", "audio", "voice"])
def test_single_stored_attachment_retains_known_and_unknown_metadata(kind):
    result = stored_media(kind, BODY, "file-reference", "fixture.bin", "application/octet-stream")
    assert result[0].kind == kind
    assert result[0].caption == BODY
    assert result[0].file_name == "fixture.bin"
    assert result[0].mime_type == "application/octet-stream"
    assert stored_media("text", BODY, None) == []


@pytest.mark.parametrize(
    "raw",
    [
        "not-json",
        "null",
        "[]",
        '{"items":[]}',
        '{"version":3,"items":[]}',
        '{"version":true,"items":[]}',
        '{"items":[],"unknown":true}',
        '[{"type":"photo"}]',
        '[{"type":"unknown","file_id":"fixture"}]',
        '[{"type":"photo","file_id":"fixture","caption_entities":[{"type":"bold"}]}]',
        '[{"type":"photo","file_id":"fixture","caption_text":"x","caption_entities":[{"type":"bold"}]}]',
    ],
)
def test_invalid_album_metadata_is_rejected_whole_without_silently_skipping_items(raw):
    with pytest.raises(MediaUnavailable):
        decode_album(raw, BODY)


@pytest.mark.parametrize(
    "file_id", ["", "https://example.test/file", "attach://file", "/tmp/file", "line\nbreak"]
)
def test_only_opaque_telegram_references_are_accepted(file_id):
    with pytest.raises(InvalidAttachment):
        Attachment("photo", file_id, BODY)
    raw = json.dumps([{"type": "photo", "file_id": file_id}])
    with pytest.raises(MediaUnavailable):
        decode_album(raw, BODY)


def test_unknown_stored_media_and_missing_reference_have_no_unsafe_fallback():
    with pytest.raises(MediaUnavailable):
        stored_media("unknown", BODY, "file-reference")
    with pytest.raises(MediaUnavailable):
        stored_media("photo", BODY, None)
    with pytest.raises(InvalidAttachment):
        Attachment("unknown", "file-reference", BODY)


def test_album_protocol_bounds_and_kind_rules_do_not_truncate_data():
    photo = Attachment("photo", "photo", BODY)
    voice = Attachment("voice", "voice", BODY)
    document = Attachment("document", "document", BODY)
    with pytest.raises(ValueError):
        album((photo,))
    oversized = (photo,) * 11
    with pytest.raises(ValueError):
        album(oversized)
    with pytest.raises(ValueError):
        album((photo, voice))
    with pytest.raises(ValueError):
        album((photo, document))
    raw = json.dumps([{"type": "photo", "file_id": "file"}] * 11)
    with pytest.raises(MediaUnavailable):
        decode_album(raw, BODY)
