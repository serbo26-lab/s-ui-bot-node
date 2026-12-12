"""Cross-message replacement disables old callbacks without losing historical Back."""

import pytest
from aiogram.exceptions import TelegramBadRequest

from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import NavigationUnavailable, ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.support.models import Actor
from sui_bot.telegram.support.params import HistoryParams
from tests.test_support_browser import browser as browser
from tests.test_support_browser import open_administrative
from tests.test_support_inline_reply import input_context, sender
from tests.test_support_publication import ADMIN, NOW
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application


async def show(application, message_id, *, previous=None, parent=None):
    return await application.publisher.show(
        ADMIN,
        HistoryParams(ticket_id=application.backend.receipt.ticket_id),
        message_id,
        replaces_token=previous,
        parent_token=parent,
    )


async def test_confirmed_cross_message_replacement_retires_callbacks_but_preserves_back_source(
    application,
):
    backend = application.backend
    old = await show(application, 10)
    new = await show(application, 20, previous=old.token, parent=old.token)
    assert new.phase == "complete"
    stale = callback_data(old.token, "refresh")
    with pytest.raises(NavigationUnavailable):
        await backend.navigation.resolve(stale, 900, 900, 10, now=NOW, administrator=True)
    origin = await backend.navigation.origin(old.token, 900, 900, now=NOW, administrator=True)
    assert origin.message_id == 10
    parent = await backend.navigation.parent(
        callback_data(new.token, "back"), 900, 900, 20, now=NOW, administrator=True
    )
    assert parent.token == old.token
    await application.publisher.clean_artifacts()
    deleted = [
        call.args[0].message_id
        for call in backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    ]
    assert deleted == [10]


async def test_an_unknown_replacement_retains_the_previous_card_and_callbacks(application):
    backend = application.backend
    old = await show(application, 10)

    async def lost(method):
        if method.__api_method__ == "editMessageText" and method.rich_message is not None:
            raise TelegramBadRequest(method, "Synthetic unsupported native view")
        if method.__api_method__ == "sendMessage":
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = lost
    new = await show(application, 20, previous=old.token)
    assert new.phase == "ambiguous"
    await application.publisher.clean_artifacts()
    await backend.navigation.resolve(
        callback_data(old.token, "refresh"), 900, 900, 10, now=NOW, administrator=True
    )
    assert not any(
        call.args[0].__api_method__ == "deleteMessage" and call.args[0].message_id == 10
        for call in backend.bot.await_args_list
    )


async def test_an_unrelated_newer_binding_on_old_target_is_preserved(application):
    backend = application.backend
    old = await show(application, 10)
    unrelated = await backend.navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await backend.navigation.bind(unrelated.token, 900, 900, 10, now=NOW)
    await show(application, 20, previous=old.token)
    await application.publisher.clean_artifacts()
    await backend.navigation.resolve(
        callback_data(unrelated.token, "close"), 900, 900, 10, now=NOW, administrator=True
    )
    assert not any(
        call.args[0].__api_method__ == "deleteMessage" and call.args[0].message_id == 10
        for call in backend.bot.await_args_list
    )


async def test_finished_inline_input_is_deactivated_only_after_confirmed_replacement(browser):
    app, _, _ = browser
    await open_administrative(app)
    await app.click("ticket_0")
    original = await app.view()
    await app.click("reply")
    inline = await app.view()
    controls = sender(app).controls
    form = await input_context(app)
    from sui_bot.interaction.repository import InputCoordinator
    from sui_bot.support.forms.store import FEATURE, cancel_context

    inputs = InputCoordinator(app.database)
    inputs.register(FEATURE, cancel_context)
    await inputs.cancel(1, app.updates + 1, now=NOW)
    assert form is not None
    row = await sender(app).histories.show(
        Actor(1, True),
        HistoryParams.model_validate(original.state.params),
        2000,
        replaces_token=original.token,
    )
    assert row.phase == "complete"
    navigation = sender(app).histories.screens.navigation
    stale = callback_data(inline.token, "close")
    with pytest.raises(NavigationUnavailable):
        await navigation.resolve(
            stale,
            1,
            1,
            inline.message_id,
            now=NOW,
            administrator=True,
        )
    await controls.prompts.navigation.origin(original.token, 1, 1, now=NOW, administrator=True)
    await sender(app).histories.clean_artifacts()
    assert any(
        call.__api_method__ == "deleteMessage" and call.message_id == inline.message_id
        for call in app.session.calls
    )


async def deletion_rejected(application):
    backend = application.backend

    async def rejected(method):
        if method.__api_method__ == "deleteMessage":
            raise TelegramBadRequest(method, "Synthetic old message cannot be deleted")
        return await backend.transport(method)

    old = await show(application, 10)
    backend.bot.side_effect = rejected
    await show(application, 20, previous=old.token)
    await application.publisher.clean_artifacts()
    return old


async def test_explicit_delete_rejection_attempts_empty_markup_and_keeps_old_callbacks_inert(
    application,
):
    old = await deletion_rejected(application)
    await application.publisher.clean_artifacts()
    calls = [call.args[0] for call in application.backend.bot.await_args_list]
    deletes = [call for call in calls if call.__api_method__ == "deleteMessage"]
    assert len(deletes) == 1
    empty = [
        call
        for call in calls
        if call.__api_method__ == "editMessageReplyMarkup"
        and call.message_id == 10
        and call.reply_markup.inline_keyboard == []
    ]
    assert len(empty) == 1
    before = len(calls)
    await application.publisher.clean_artifacts()
    assert application.backend.bot.await_count == before
    stale = callback_data(old.token, "refresh")
    with pytest.raises(NavigationUnavailable):
        await application.backend.navigation.resolve(
            stale, 900, 900, 10, now=NOW, administrator=True
        )


async def test_empty_markup_fallback_is_cancelled_if_the_target_has_been_reused(application):
    await deletion_rejected(application)
    navigation = NavigationRepository(application.backend.database)
    newer = await navigation.create(900, 900, ViewState(route="example"), now=NOW)
    await navigation.bind(newer.token, 900, 900, 10, now=NOW)
    before = application.backend.bot.await_count
    await application.publisher.clean_artifacts()
    assert application.backend.bot.await_count == before
    await navigation.resolve(
        callback_data(newer.token, "close"), 900, 900, 10, now=NOW, administrator=True
    )
