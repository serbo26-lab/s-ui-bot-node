"""Delete exact accepted originals only after complete accessible presentation proof."""

import json
from datetime import timedelta

from sui_bot.content.media import Attachment
from sui_bot.content.models import Entity, RichText
from sui_bot.support.album_models import AlbumSource
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.forms.models import FormKind
from sui_bot.support.models import Actor
from sui_bot.telegram.support.params import HistoryParams
from tests.test_support_forms import BODY, PHOTO, TOPIC, configured, prompt, send
from tests.test_support_notice_resolution import scalar
from tests.test_support_publication import ADMIN
from tests.test_support_publication import publication as publication
from tests.test_support_publisher import application as application
from tests.test_support_sender_intents import form, show


def deleted(application):
    return [
        call.args[0].message_id
        for call in application.backend.bot.await_args_list
        if call.args[0].__api_method__ == "deleteMessage"
    ]


async def test_accepted_source_is_not_deleted_before_confirmed_display_and_is_deleted_once(
    application,
):
    backend = application.backend
    saved = await form(application)
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 0
    assert await application.publisher.originals.tick()
    assert deleted(application) == []
    publication = await show(application, saved)
    assert publication.phase == "complete"
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 1
    assert deleted(application) == []
    assert await application.publisher.originals.tick()
    assert deleted(application) == [11]
    assert await application.publisher.originals.tick()
    assert deleted(application) == [11]
    history = await backend.support.history(ADMIN, saved.ticket_id)
    assert history[-1].body.text == "Saved public reply"
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_original_sources") == 1


async def test_an_unknown_fallback_send_retains_the_original_and_never_queues_its_delete(
    application,
):
    saved = await form(application, body=RichText("#synthetic", (Entity("hashtag", 0, 10),)))
    backend = application.backend

    async def uncertain(method):
        if method.__api_method__ == "sendMessage":
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = uncertain
    outcome = await show(application, saved)
    assert outcome.phase == "ambiguous"
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 0
    assert await application.publisher.originals.tick()
    assert 11 not in deleted(application)


async def test_role_loss_stops_unattempted_source_deletion_without_retrying_it_forever(application):
    saved = await form(application)
    await show(application, saved)
    application.administrators.clear()
    assert await application.publisher.originals.tick()
    assert deleted(application) == []
    assert (
        await scalar(
            application.backend.database,
            "SELECT phase FROM telegram_delivery_steps WHERE job_id="
            "(SELECT job_id FROM support_input_cleanup)",
        )
        == "failed"
    )


async def test_owner_view_cannot_prove_an_administrators_private_note_source(application):
    backend = application.backend
    forms = configured(backend.database)
    value = await prompt(forms, actor=ADMIN, kind=FormKind.NOTE, ticket=backend.receipt.ticket_id)
    result = await send(forms, actor=ADMIN, payload=BODY)
    assert result.form.id == value.id
    await application.publisher.show(
        Actor(100), HistoryParams(ticket_id=backend.receipt.ticket_id), 20
    )
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 0
    # A complete administrative page includes a note in its accessible references,
    # independently of the public-only unseen receipt list.
    await application.publisher.show(ADMIN, HistoryParams(ticket_id=backend.receipt.ticket_id), 10)
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 1
    assert await application.publisher.originals.tick()
    assert deleted(application) == [2]


async def test_topic_needs_matching_subject_and_body_accessibility_before_cleanup(application):
    backend = application.backend
    forms = configured(backend.database)
    owner = Actor(101)
    application.allowed.add(owner.user_id)
    await prompt(forms, actor=owner)
    await send(forms, actor=owner)
    saved = await send(forms, BODY, actor=owner, update=102, message=3)
    ticket_id = saved.receipt.ticket_id
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 0
    async with backend.database.transaction() as connection:
        await connection.execute(
            "UPDATE support_tickets SET subject='Changed synthetic subject' WHERE id=?",
            (ticket_id,),
        )
    await application.publisher.show(owner, HistoryParams(ticket_id=ticket_id), 20)
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 1
    async with backend.database.transaction() as connection:
        await connection.execute(
            "UPDATE support_tickets SET subject=? WHERE id=?", (TOPIC.body.text, ticket_id)
        )
    await application.publisher.show(owner, HistoryParams(ticket_id=ticket_id), 20)
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 2
    assert await application.publisher.originals.tick()
    assert sorted(deleted(application)) == [2, 3]


async def test_completed_proof_remains_durable_after_process_reconstruction(application):
    saved = await form(application)
    publication = await show(application, saved)
    async with (
        application.backend.database.connect() as connection,
        connection.execute(
            "SELECT accessible_json FROM support_presentations WHERE view_token=?",
            (publication.token,),
        ) as cursor,
    ):
        accessible = json.loads((await cursor.fetchone())[0])
    assert [saved.result_message_id, 1] in accessible
    restarted = application.build()
    assert await restarted.originals.tick()
    assert deleted(application) == [11]


async def test_late_album_source_is_not_deleted_by_the_earlier_displayed_revision(application):
    await form(application, save=False)
    backend = application.backend
    forms = configured(backend.database)
    saved = await send(
        forms, PHOTO, actor=ADMIN, update=2, message=11, group_id="synthetic-cleanup-album"
    )
    await show(application, saved.form)
    await SupportAlbums(backend.database).append(
        ADMIN,
        AlbumSource(900, "synthetic-cleanup-album", 12),
        Attachment("photo", "synthetic-late-cleanup", RichText("Late caption")),
    )
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 1
    assert await application.publisher.originals.tick()
    assert deleted(application) == [11]
    assert await application.publisher.tick()
    assert deleted(application) == [11, 12]
    history = await backend.support.history(ADMIN, saved.receipt.ticket_id)
    assert history[-1].content_revision == 2
    assert "synthetic-late-cleanup" in history[-1].file_id


async def test_positive_ordinary_footer_proves_the_original_without_deleting_the_new_ui(
    application,
):
    saved = await form(application, body=RichText("#synthetic", (Entity("hashtag", 0, 10),)))
    publication = await show(application, saved)
    assert publication.phase == "complete"
    assert publication.shown_message_id != 10
    assert await application.publisher.originals.tick()
    assert 11 in deleted(application)
    assert publication.shown_message_id not in deleted(application)


async def test_unknown_delete_retries_only_the_same_known_original_with_finite_shared_work(
    application,
):
    saved = await form(application)
    await show(application, saved)
    backend = application.backend
    uncertain = True

    async def transport(method):
        nonlocal uncertain
        if uncertain and method.__api_method__ == "deleteMessage":
            uncertain = False
            raise TimeoutError()
        return await backend.transport(method)

    backend.bot.side_effect = transport
    assert await application.publisher.originals.tick()
    assert await scalar(backend.database, "SELECT COUNT(*) FROM support_input_cleanup") == 1
    application.clock.now += timedelta(seconds=2)
    assert await application.publisher.originals.tick()
    assert deleted(application) == [11, 11]
    assert (
        await scalar(
            backend.database,
            "SELECT phase FROM telegram_delivery_steps WHERE job_id="
            "(SELECT job_id FROM support_input_cleanup)",
        )
        == "done"
    )
