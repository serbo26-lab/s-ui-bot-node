"""Owner-scoped SQL directory and complete native/ordinary history presentations."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiogram.types import InputRichBlockPhoto, MessageEntity
from pydantic import ValidationError

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.support.directory_models import TicketFilter
from sui_bot.support.media import album
from sui_bot.support.models import Actor, Payload, TicketUnavailable
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.links import user_reference
from sui_bot.telegram.support.copy import SupportCopy
from sui_bot.telegram.support.directory import DirectoryViews
from sui_bot.telegram.support.history import PAGE_TEXT_BUDGET, HistoryViews
from sui_bot.telegram.support.params import (
    ADMIN_DIRECTORY,
    ADMIN_HISTORY,
    DIRECTORY,
    HISTORY,
    Cursor,
    DirectoryParams,
    HistoryParams,
)
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository

NOW = datetime(2026, 12, 12, 10, 30, tzinfo=UTC)
OWNER, OTHER, ADMIN = Actor(100), Actor(200), Actor(900, True)
BODY = Payload(RichText("🌐 Help", (Entity("bold", 3, 4),)))


@pytest.fixture
async def views(tmp_path):
    database = Database(tmp_path / "screens.sqlite")
    await migrate(database)
    content = ContentRepository(database)
    resources = json.loads(
        (Path(__file__).parents[1] / "resources/prototype.ru.json").read_text(encoding="utf-8")
    )
    await content.seed({key: RichText(value["text"]) for key, value in resources.items()})
    support = SupportRepository(database)
    copy = SupportCopy(content)
    return SimpleNamespace(
        database=database,
        support=support,
        content=content,
        copy=copy,
        directory=DirectoryViews(support, copy),
        history=HistoryViews(support, copy),
    )


async def create(views, *, actor=OWNER, body=BODY, subject="Connection", username="Snapshot"):
    return await views.support.create(
        actor, subject, body, source_key="first", username=username, now=NOW
    )


async def screen(views, receipt, *, actor=OWNER, before=None):
    return await views.history.build(
        actor, HistoryParams(ticket_id=receipt.ticket_id, before=before), back=True
    )


async def identity(views, username):
    await CustomerRepository(views.database).observe(
        TelegramIdentity(telegram_id=100, username=username, first_name="Example"), NOW
    )


def ticket_rows(value):
    return [row[0].label for row in value.buttons if row[0].action.startswith("ticket_")]


def texts(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(texts(item) for item in value)
    return texts(value.text)


async def test_empty_directory_uses_editable_sql_copy_and_does_not_invent_demo_tickets(views):
    value = await views.directory.build(OWNER, DirectoryParams(), back=False)
    assert value.state.route == DIRECTORY
    assert not ticket_rows(value)
    assert "Здесь пока нет обращений" in value.body.text
    await views.content.update(
        "support.directory.title", RichText("Custom tickets"), expected_revision=1
    )
    changed = await views.directory.build(ADMIN, DirectoryParams(), back=True)
    assert changed.title.text == "Custom tickets"
    assert changed.state.route == ADMIN_DIRECTORY
    assert any(button.action == "back" for row in changed.buttons for button in row)


async def test_directory_keeps_query_filter_and_full_pagination_in_navigation_state(views):
    for identifier in range(12):
        await create(views, actor=Actor(1000 + identifier), subject="Need help")
    params = DirectoryParams(selected=TicketFilter.OPEN, query="Need")
    first = await views.directory.build(ADMIN, params, back=True)
    assert len(ticket_rows(first)) == 10
    assert first.body.text == "Ждут поддержки\nПоиск: Need"
    assert first.state.params["query"] == "Need"
    target = DirectoryParams.model_validate({**first.state.params, **first.state.actions["next"]})
    assert target.selected == TicketFilter.OPEN
    assert target.query == "Need"
    second = await views.directory.build(ADMIN, target, back=True)
    assert len(ticket_rows(second)) == 2
    assert second.body.text == first.body.text
    assert "next" not in second.state.actions
    assert not set(ticket_rows(first)).intersection(ticket_rows(second))
    assert len([name for name in second.state.actions if name.startswith("filter_")]) == 4
    assert "✓ Ждут поддержки" in [button.label for row in second.buttons for button in row]


async def test_directory_and_history_use_current_username_including_explicit_removal(views):
    receipt = await create(views)
    await identity(views, "Current")
    current = await views.directory.build(ADMIN, DirectoryParams(), back=False)
    assert "@Current" in ticket_rows(current)[0]
    value = await screen(views, receipt, actor=ADMIN)
    assert "@Current" in value.controls.body.text
    links = [entity for entity in value.controls.body.entities if entity.type == "text_link"]
    assert len(links) == 1
    assert links[0].attributes == {"url": "tg://user?id=100"}
    await identity(views, None)
    cleared = await views.directory.build(ADMIN, DirectoryParams(), back=False)
    assert "@Snapshot" not in ticket_rows(cleared)[0]
    assert "100" in ticket_rows(cleared)[0]
    assert "@Snapshot" not in (await screen(views, receipt)).controls.body.text
    assert (await views.support.get(OWNER, receipt.ticket_id)).username == "Snapshot"


async def test_only_customer_history_previews_topics_and_admin_buttons_open_full_tickets(views):
    subject = "Long topic " * 20
    receipt = await create(views, subject=subject)
    directory = await views.directory.build(ADMIN, DirectoryParams(), back=False)
    assert directory.body.text == "Все\nПоиск: без запроса"
    assert ticket_rows(directory) == [f"🟠 №{receipt.ticket_id} — @Snapshot — +1"]
    assert directory.state.actions["ticket_0"] == {"ticket_id": receipt.ticket_id}
    assert subject in (await screen(views, receipt, actor=ADMIN)).controls.body.text
    customer = await views.directory.build(OWNER, DirectoryParams(), back=False)
    assert "Long topic" in customer.body.text
    assert "…" in customer.body.text
    assert subject in (await screen(views, receipt)).controls.body.text
    assert (await views.support.get(OWNER, receipt.ticket_id)).subject == subject


async def test_default_history_shows_latest_messages_chronologically_with_exact_older_cursor(views):
    receipt = await create(views)
    for number in range(2, 15):
        await views.support.reply(
            OWNER,
            receipt.ticket_id,
            Payload(RichText(f"Reply {number}")),
            source_key=f"reply-{number}",
            now=NOW + timedelta(minutes=number),
        )
    latest = await screen(views, receipt)
    assert [entry.source.id for entry in latest.entries] == list(range(3, 15))
    assert latest.controls.state.actions["older"] == {"before": 3}
    assert latest.controls.state.route == HISTORY
    older = await screen(views, receipt, before=3)
    assert [entry.source.id for entry in older.entries] == [1, 2]
    assert "older" not in older.controls.state.actions
    assert await views.support.unseen(ADMIN, receipt.ticket_id) == 14


async def test_public_history_never_contains_private_notes_or_their_display_receipts(views):
    receipt = await create(views)
    note = await views.support.reply(
        ADMIN,
        receipt.ticket_id,
        Payload(RichText("PRIVATE NOTE", (Entity("italic", 0, 12),))),
        source_key="note",
        note=True,
        now=NOW,
    )
    owner = await screen(views, receipt)
    assert "PRIVATE NOTE" not in " ".join(entry.body.text for entry in owner.entries)
    admin = await screen(views, receipt, actor=ADMIN)
    assert admin.controls.state.route == ADMIN_HISTORY
    assert admin.entries[-1].body.text == "PRIVATE NOTE"
    assert "Заметка для команды" in admin.entries[-1].heading.text
    assert "900" in admin.entries[-1].heading.text
    assert note.message_id not in {item.message_id for item in admin.displayed}


@pytest.mark.parametrize("kind", ["photo", "document", "video", "audio", "voice"])
async def test_every_supported_media_is_real_native_content_and_an_ordinary_reference_plan(
    views, kind
):
    body = Payload(BODY.body, kind, "synthetic-reference", "fixture.bin", "fixture/type")
    receipt = await create(views, body=body)
    history = await screen(views, receipt)
    native = history.native()
    assert native is not None
    expected_type = "voice_note" if kind == "voice" else kind
    assert expected_type in {str(block.type) for block in native.blocks}
    media = next(block for block in native.blocks if str(block.type) == expected_type)
    assert texts(media.caption.text) == BODY.body.text
    ordinary = history.ordinary(OWNER.user_id)
    method = next(item for item in ordinary if item.__api_method__.lower() == "send" + kind)
    assert getattr(method, kind) == "synthetic-reference"
    assert method.caption == BODY.body.text
    assert method.caption_entities[0].offset == 3
    assert method.parse_mode is None
    assert history.entries[0].source.id in {item.message_id for item in history.displayed}


async def test_album_repeated_captions_and_metadata_are_not_deduplicated_in_either_presentation(
    views,
):
    first = Attachment("photo", "synthetic-photo-one", BODY.body)
    second = Attachment("photo", "synthetic-photo-two", BODY.body)
    receipt = await create(views, body=album((first, second)))
    value = await screen(views, receipt)
    photos = [block for block in value.native().blocks if isinstance(block, InputRichBlockPhoto)]
    assert [block.photo.media for block in photos] == [first.file_id, second.file_id]
    assert [texts(block.caption.text) for block in photos] == [BODY.body.text, BODY.body.text]
    methods = [method for method in value.ordinary(100) if method.__api_method__ == "sendPhoto"]
    assert [method.photo for method in methods] == [first.file_id, second.file_id]
    assert [method.caption for method in methods] == [BODY.body.text, BODY.body.text]


async def test_unsupported_native_entity_requests_complete_ordinary_fallback(views):
    body = Payload(RichText("#topic preserved", (Entity("hashtag", 0, 6),)))
    receipt = await create(views, body=body)
    value = await screen(views, receipt)
    assert value.native() is None
    ordinary = value.ordinary(OWNER.user_id)
    matching = next(
        method for method in ordinary if body.body.text in (getattr(method, "text", "") or "")
    )
    assert any(entity.type == "hashtag" for entity in matching.entities)
    assert all(isinstance(entity, MessageEntity) for entity in matching.entities)


async def test_long_legacy_caption_remains_complete_in_native_and_ordinary_continuations(views):
    caption = RichText("x" * 6000, (Entity("bold", 0, 6000),))
    receipt = await create(views, body=Payload(caption, "document", "synthetic-document"))
    value = await screen(views, receipt)
    media = next(block for block in value.native().blocks if str(block.type) == "document")
    assert texts(media.caption.text) == caption.text
    methods = value.ordinary(OWNER.user_id)
    index = next(
        index for index, method in enumerate(methods) if method.__api_method__ == "sendDocument"
    )
    chunks = [methods[index].caption, *(method.text for method in methods[index + 1 :])]
    assert "".join(chunks) == caption.text
    assert len(methods[index].caption) <= 1024
    assert all(len(method.text) <= 4096 for method in methods[index + 1 :])


async def test_page_budget_uses_whole_messages_and_retains_all_older_history(views):
    receipt = await create(views)
    long = Payload(RichText("x" * (PAGE_TEXT_BUDGET + 1)))
    reply = await views.support.reply(OWNER, receipt.ticket_id, long, source_key="long", now=NOW)
    value = await screen(views, receipt)
    assert len(value.entries) == 1
    assert value.entries[0].body == long.body
    assert value.controls.state.actions["older"] == {"before": reply.message_id}
    older = await screen(views, receipt, before=reply.message_id)
    assert older.entries[0].body == BODY.body


async def test_media_dense_pages_leave_room_for_complete_durable_delivery_plans(views):
    payload = album(
        tuple(Attachment("photo", f"synthetic-photo-{index}", RichText("")) for index in range(10))
    )
    receipt = await create(views, body=payload)
    for index in range(11):
        await views.support.reply(
            OWNER, receipt.ticket_id, payload, source_key=f"album-{index}", now=NOW
        )
    value = await screen(views, receipt)
    assert len(value.entries) == 10
    assert len(value.ordinary(OWNER.user_id)) < 128
    oldest = value.controls.state.actions["older"]["before"]
    older = await screen(views, receipt, before=oldest)
    assert len(older.entries) == 2
    assert len(value.entries) + len(older.entries) == 12


async def test_unavailable_stored_attachment_reports_the_problem_without_marking_it_shown(views):
    receipt = await create(views, body=Payload(BODY.body, "album", "invalid-album-json"))
    value = await screen(views, receipt, actor=ADMIN)
    assert BODY.body.text in value.entries[0].body.text
    assert "Вложение не открылось" in value.entries[0].body.text
    assert not value.entries[0].accessible
    assert not value.displayed
    assert (await views.support.history(ADMIN, receipt.ticket_id))[
        0
    ].file_id == "invalid-album-json"


async def test_auto_close_system_message_resolves_sql_copy_without_mutating_the_original(views):
    receipt = await create(views)
    await views.support.reply(ADMIN, receipt.ticket_id, BODY, source_key="admin", now=NOW)
    await views.support.auto_close(now=NOW + timedelta(hours=48))
    value = await screen(views, receipt)
    assert "За 48 ч. после ответа поддержки" in value.entries[-1].body.text
    assert value.entries[-1].source.body.text == "support.event.auto_closed"
    assert "Событие" in value.entries[-1].heading.text
    assert value.controls.state.params["revision"] == 3


async def test_foreign_ticket_is_rejected_before_rendering_or_ordinary_plan_creation(views):
    receipt = await create(views)
    params = HistoryParams(ticket_id=receipt.ticket_id)
    with pytest.raises(TicketUnavailable):
        await views.history.build(OTHER, params, back=True)


async def test_dates_use_the_selected_iana_timezone_and_sql_format(views):
    assert await views.copy.stamp(NOW) == "12.12.2026 13:30"
    other = SupportCopy(views.content, "UTC")
    assert await other.stamp(NOW) == "12.12.2026 10:30"
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError):
        await views.copy.stamp(naive)


@pytest.mark.parametrize(
    "bad", [{"status_rank": True}, {"updated_at": datetime(2026, 12, 12)}, {"ticket_id": 0}]
)
def test_stored_cursor_rejects_boolean_naive_and_invalid_identity(bad):
    payload = {"status_rank": 0, "updated_at": NOW, "ticket_id": 1, **bad}
    with pytest.raises(ValidationError):
        Cursor.model_validate(payload)


@pytest.mark.parametrize("identifier", [True, 0, -1])
def test_telegram_user_link_uses_a_strict_identity_instead_of_untrusted_url_text(identifier):
    with pytest.raises(ValueError):
        user_reference(identifier)


async def test_owner_never_gets_staff_ids_or_profile_links_under_legacy_copy(views):
    receipt = await create(views)
    await views.content.update(
        "support.history.entry", RichText("ID {sender} / {author}"), expected_revision=1
    )
    await views.content.update(
        "support.history.summary", RichText("ID {tgid}"), expected_revision=1
    )
    operator = Actor(987654321, True)
    await views.support.reply(operator, receipt.ticket_id, BODY, source_key="public", now=NOW)
    owner = await screen(views, receipt)
    assert "Вы" in owner.entries[0].heading.text
    assert "Поддержка" in owner.entries[1].heading.text
    native = owner.native()
    assert native is not None
    for message in (native, *owner.ordinary(OWNER.user_id)):
        serialized = message.model_dump_json(fallback=str)
        assert "987654321" not in serialized
        assert "tg://user" not in serialized
    staff = await screen(views, receipt, actor=operator)
    assert "987654321" in staff.entries[-1].heading.text


@pytest.mark.parametrize("actor", [OWNER, ADMIN])
async def test_saved_ordinary_preference_returns_to_automatic_history(views, actor):
    receipt = await create(views)
    params = HistoryParams(ticket_id=receipt.ticket_id, presentation="ordinary")
    page = await views.history.build(actor, params, back=True)
    state = page.controls.state
    assert state.params["presentation"] == "native"
    assert page.native() is not None
    assert not {"native", "ordinary"} & state.actions.keys()
    assert not {"native", "ordinary"} & {
        button.action for row in page.controls.buttons for button in row
    }


async def test_old_page_identifies_a_later_reply_without_exposing_a_note(views):
    receipt = await create(views)
    before = receipt.message_id + 1
    await views.support.reply(
        ADMIN, receipt.ticket_id, BODY, source_key="private", note=True, now=NOW
    )
    visible = await screen(views, receipt, before=before)
    assert "latest" not in visible.controls.state.actions
    assert "новые сообщения" not in visible.controls.body.text
    await views.support.reply(ADMIN, receipt.ticket_id, BODY, source_key="public", now=NOW)
    old = await screen(views, receipt, before=before)
    assert "Поддержка ответила" not in old.controls.body.text
    assert "новые сообщения" in old.controls.body.text
    assert "(стр. 1)" not in old.controls.title.text
    assert "latest" in old.controls.state.actions
    assert [entry.source.sender_role for entry in old.entries] == ["user"]
    current = await screen(views, receipt)
    assert "Поддержка ответила" in current.controls.body.text
    assert [entry.source.sender_role for entry in current.entries] == ["user", "admin"]
    assert "refresh" not in old.controls.state.actions
    assert "refresh" in current.controls.state.actions
    assert len(current.controls.buttons) == 3
    assert [button.action for button in current.controls.buttons[0]] == ["reply", "refresh"]
    assert current.controls.buttons[-1][-1].label == "Закрыть"


async def test_unavailable_latest_reply_does_not_claim_a_visible_answer(views):
    receipt = await create(views)
    await views.support.reply(
        ADMIN,
        receipt.ticket_id,
        Payload(BODY.body, "album", "invalid-album-json"),
        source_key="missing",
        now=NOW,
    )
    current = await screen(views, receipt)
    assert "Поддержка ответила" not in current.controls.body.text
    assert "Вложение не открылось" in current.controls.body.text
    assert len(current.displayed) == 1
