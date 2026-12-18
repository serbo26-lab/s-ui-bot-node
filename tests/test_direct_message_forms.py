"""One confirmed text operation, pinned identity and actual shared delivery receipts."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import Chat, Message

from sui_bot.content.models import Entity, RichText
from sui_bot.direct_messages.delivery import DirectDeliveries
from sui_bot.direct_messages.forms import DirectMessages
from sui_bot.direct_messages.models import DirectMessageUnavailable
from sui_bot.direct_messages.recipients import Recipients
from sui_bot.direct_messages.store import FEATURE, cancel_context
from sui_bot.interaction.models import InputUnavailable
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import migrate
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository
from tests.test_catalog_editing import NOW, source


@pytest.fixture
async def app(tmp_path):
    database = Database(tmp_path / "direct.sqlite")
    await migrate(database)
    users = CustomerRepository(database)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    role = {"enabled": True}
    clock = SimpleNamespace(now=NOW)
    bot = AsyncMock(spec=Bot)
    bot.return_value = Message(message_id=500, date=NOW, chat=Chat(id=42, type="private"))
    delivery = DirectDeliveries(
        bot,
        database,
        lambda actor: actor == 100 and role["enabled"],
        recipient_allowed=lambda user_id: user_id in (42, 43),
        clock=lambda: clock.now,
    )
    forms = DirectMessages(inputs, Recipients(users), delivery.queue)
    return SimpleNamespace(
        database=database,
        users=users,
        inputs=inputs,
        role=role,
        clock=clock,
        bot=bot,
        delivery=delivery,
        forms=forms,
        origin=await source(database),
        update=0,
    )


async def capture(app, value):
    app.update += 1
    context = await app.inputs.current(100, now=app.clock.now)
    return await app.forms.capture(context, value, app.update, now=app.clock.now)


async def preview(app, query="42", body=None):
    app.update += 1
    await app.forms.begin(app.origin, app.update, now=app.clock.now)
    captured = await capture(app, RichText(query))
    assert captured.form.phase == "body"
    captured = await capture(app, body or RichText("Synthetic direct message"))
    assert captured.form.phase == "preview"
    return captured.form


async def confirm(app, form):
    app.update += 1
    return await app.forms.confirm(form.id, 100, form.revision, app.update, now=app.clock.now)


async def count(app, table):
    async with (
        app.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM " + table) as cursor,
    ):
        return (await cursor.fetchone())[0]


async def identity(app, identifier, username):
    return await app.users.observe(
        TelegramIdentity(
            telegram_id=identifier, username=username, first_name="Synthetic recipient"
        ),
        app.clock.now,
    )


async def test_numeric_unknown_recipient_is_allowed_without_creating_a_customer_or_support_ticket(
    app,
):
    body = RichText("👩‍💻 Bold text", (Entity("bold", 6, 9),))
    form = await preview(app, body=body)
    assert form.recipient.telegram_id == 42
    assert await count(app, "customers") == 0
    assert await count(app, "telegram_delivery_jobs") == 0
    job = await confirm(app, form)
    saved = await app.forms.get(form.id, 100, now=NOW)
    assert saved.phase == "saved"
    assert await app.inputs.current(100, now=NOW) is None
    assert (await app.delivery.advance(job)).phase == "done"
    request = app.bot.call_args.args[0]
    assert isinstance(request, SendMessage)
    assert request.chat_id == 42
    assert request.text == body.text
    assert request.entities[0].model_dump(exclude_none=True) == body.entities[0].to_dict()
    assert request.parse_mode is None
    assert request.reply_markup is None
    assert await count(app, "support_tickets") == 0
    assert await count(app, "commercial_orders") == 0


async def test_confirmation_replay_and_concurrent_delivery_send_once(app):
    form = await preview(app)
    results = await asyncio.gather(confirm(app, form), confirm(app, form))
    assert results[0] == results[1]
    await asyncio.gather(*(app.delivery.advance(results[0]) for _ in range(2)))
    assert app.bot.await_count == 1
    assert (await app.delivery.repository.get(results[0])).phase == "done"
    app.clock.now += timedelta(days=2)
    assert await confirm(app, form) == results[0]
    await app.delivery.advance(results[0])
    assert app.bot.await_count == 1


async def test_username_ambiguity_requires_explicit_id_and_does_not_follow_later_name_changes(app):
    await identity(app, 42, "SameName")
    await identity(app, 43, "samename")
    app.update += 1
    await app.forms.begin(app.origin, app.update, now=NOW)
    captured = await capture(app, RichText("@SAMENAME"))
    form = captured.form
    assert form.phase == "choose"
    assert form.recipient is None
    assert not (await app.inputs.current(100, now=NOW)).awaiting
    app.update += 1
    selected = await app.forms.choose(form.id, 100, form.revision, app.update, 43, now=NOW)
    assert selected.recipient.telegram_id == 43
    captured = await capture(app, RichText("Pinned recipient text"))
    app.clock.now += timedelta(seconds=1)
    await identity(app, 43, None)
    app.bot.return_value = Message(message_id=501, date=NOW, chat=Chat(id=43, type="private"))
    job = await confirm(app, captured.form)
    await app.delivery.advance(job)
    assert app.bot.call_args.args[0].chat_id == 43


@pytest.mark.parametrize(
    "query,problem",
    [
        (None, "query_invalid"),
        ("", "query_invalid"),
        ("0", "query_invalid"),
        ("-1", "query_invalid"),
        ("@missing", "recipient_missing"),
        ("invalid query", "query_invalid"),
        ("9" * 66, "query_invalid"),
    ],
)
async def test_invalid_or_missing_recipient_keeps_the_same_prompt(app, query, problem):
    app.update += 1
    form = await app.forms.begin(app.origin, app.update, now=NOW)
    result = await capture(app, RichText(query) if query is not None else None)
    assert result.problem == problem
    assert (await app.forms.get(form.id, 100, now=NOW)).phase == "recipient"
    assert (await app.inputs.current(100, now=NOW)).awaiting
    assert await count(app, "telegram_delivery_jobs") == 0


@pytest.mark.parametrize(
    "body,problem", [(None, "text_only"), ("   ", "empty_text"), ("x" * 4097, "text_too_long")]
)
async def test_body_is_text_only_bounded_and_never_queued_before_preview(app, body, problem):
    app.update += 1
    await app.forms.begin(app.origin, app.update, now=NOW)
    await capture(app, RichText("42"))
    result = await capture(app, RichText(body) if body is not None else None)
    assert result.problem == problem
    assert (await app.inputs.current(100, now=NOW)).awaiting
    assert await count(app, "telegram_delivery_jobs") == 0


async def test_old_confirmation_cannot_send_the_replacement_text(app):
    old = await preview(app)
    app.update += 1
    await app.forms.input_again(old.id, 100, old.revision, app.update, now=NOW)
    new = (await capture(app, RichText("Replacement body"))).form
    with pytest.raises(DirectMessageUnavailable):
        await confirm(app, old)
    assert await count(app, "telegram_delivery_jobs") == 0
    job = await confirm(app, new)
    with pytest.raises(DirectMessageUnavailable):
        await confirm(app, old)
    await app.delivery.advance(job)
    assert app.bot.call_args.args[0].text == "Replacement body"


async def test_queue_and_confirmation_receipt_roll_back_together_then_retry_safely(app):
    form = await preview(app)
    original = app.forms.queue

    async def interrupted(*args):
        await original(*args)
        raise RuntimeError("Synthetic interrupted transaction")

    app.forms.queue = interrupted
    with pytest.raises(RuntimeError):
        await confirm(app, form)
    assert await count(app, "telegram_delivery_jobs") == 0
    assert (await app.forms.get(form.id, 100, now=NOW)).phase == "preview"
    app.forms.queue = original
    assert await confirm(app, form)
    assert await count(app, "telegram_delivery_jobs") == 1


async def test_preview_expiry_blocks_confirmation_but_confirmed_delivery_survives_expiry(app):
    form = await preview(app)
    app.clock.now += timedelta(hours=2)
    with pytest.raises(DirectMessageUnavailable):
        await confirm(app, form)
    app.clock.now = NOW
    job = await confirm(app, form)
    app.clock.now += timedelta(hours=2)
    assert (await app.delivery.advance(job)).phase == "done"


async def test_unknown_telegram_outcome_is_not_retried_after_reconstruction(app):
    form = await preview(app)
    app.bot.side_effect = TelegramNetworkError(
        method=SendMessage(chat_id=42, text="unused"), message="Synthetic timeout"
    )
    job = await confirm(app, form)
    assert (await app.delivery.advance(job)).phase == "ambiguous"
    restored = DirectDeliveries(
        app.bot,
        app.database,
        lambda actor: True,
        recipient_allowed=lambda user_id: user_id == 42,
        clock=lambda: app.clock.now,
    )
    assert (await restored.advance(job)).phase == "ambiguous"
    assert app.bot.await_count == 1


async def test_forbidden_delivery_has_a_terminal_result_without_repeated_sends(app):
    form = await preview(app)
    app.bot.side_effect = TelegramForbiddenError(
        method=SendMessage(chat_id=42, text="unused"), message="Synthetic blocked chat"
    )
    job = await confirm(app, form)
    assert (await app.delivery.advance(job)).phase == "failed"
    await app.delivery.advance(job)
    assert app.bot.await_count == 1


async def test_rate_limit_is_retried_only_after_the_known_retry_interval(app):
    form = await preview(app)
    app.bot.side_effect = [
        TelegramRetryAfter(
            method=SendMessage(chat_id=42, text="unused"),
            message="Synthetic rate limit",
            retry_after=5,
        ),
        app.bot.return_value,
    ]
    job = await confirm(app, form)
    assert (await app.delivery.advance(job)).phase == "ready"
    await app.delivery.advance(job)
    assert app.bot.await_count == 1
    app.clock.now += timedelta(seconds=5)
    assert (await app.delivery.advance(job)).phase == "done"
    assert app.bot.await_count == 2


async def test_revoked_administrator_cannot_confirm_or_send_an_unstarted_operation(app):
    form = await preview(app)
    app.role["enabled"] = False
    with pytest.raises(DirectMessageUnavailable):
        await confirm(app, form)
    assert await count(app, "telegram_delivery_jobs") == 0
    app.role["enabled"] = True
    job = await confirm(app, form)
    app.role["enabled"] = False
    assert (await app.delivery.advance(job)).phase == "failed"
    app.role["enabled"] = True
    assert (await app.delivery.advance(job)).phase == "failed"
    assert app.bot.await_count == 0


async def test_cancel_or_replacement_form_cannot_be_confirmed_later(app):
    form = await preview(app)
    app.update += 1
    await app.forms.cancel(form.id, 100, form.revision, app.update, now=NOW)
    with pytest.raises(DirectMessageUnavailable):
        await confirm(app, form)
    assert await count(app, "telegram_delivery_jobs") == 0


async def test_media_input_during_preview_cannot_replace_the_confirmed_text(app):
    form = await preview(app)
    with pytest.raises(InputUnavailable):
        await capture(app, None)
    assert (await app.forms.get(form.id, 100, now=NOW)).body == form.body
    assert await count(app, "telegram_delivery_jobs") == 0
