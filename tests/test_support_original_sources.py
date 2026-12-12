"""Accepted original IDs share the input transaction; invalid/legacy input is not guessed."""

import aiosqlite
import pytest

from sui_bot.content.media import Attachment
from sui_bot.content.models import RichText
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.album_models import AlbumSource
from sui_bot.support.albums import SupportAlbums
from sui_bot.support.forms.models import FormPhase
from sui_bot.support.repository import SupportRepository
from tests.test_support_forms import BODY, NOW, OWNER, PHOTO, prompt, ready, send
from tests.test_support_forms import store as store


async def sources(support):
    async with (
        support.database.connect() as connection,
        connection.execute(
            "SELECT source_message_id,content_revision,topic_hash FROM support_original_sources "
            "ORDER BY source_message_id"
        ) as cursor,
    ):
        return [tuple(row) for row in await cursor.fetchall()]


async def test_topic_and_body_sources_are_recorded_only_after_their_own_acceptance(store):
    support, inputs = store
    await prompt(inputs)
    assert await sources(support) == []
    await send(inputs)
    (topic,) = await sources(support)
    assert topic[0] == 2
    assert len(topic[2]) == 64
    await send(inputs, BODY, update=102, message=3)
    assert (await sources(support))[1] == (3, 1, None)


async def test_invalid_topic_and_cancelled_input_do_not_enroll_an_original_for_deletion(store):
    support, inputs = store
    form = await prompt(inputs)
    invalid = await send(inputs, PHOTO)
    assert invalid.invalid
    assert await sources(support) == []
    await inputs.cancel(form.id, OWNER, 102, now=NOW)
    assert await sources(support) == []


async def test_late_album_sources_keep_the_revision_that_actually_contains_each_file(store):
    support, inputs = store
    await ready(inputs)
    await send(inputs, PHOTO, update=102, message=3, group_id="synthetic-source-album")
    albums = SupportAlbums(support.database)
    source = AlbumSource(100, "synthetic-source-album", 4)
    attachment = Attachment("photo", "synthetic-late-source", RichText("Late file"))
    await albums.append(OWNER, source, attachment)
    assert (await sources(support))[-1] == (4, 2, None)
    assert (await albums.append(OWNER, source, attachment)).replayed
    assert len(await sources(support)) == 3


async def test_source_registration_failure_rolls_back_posting_and_keeps_the_same_input(store):
    support, inputs = store
    form = await ready(inputs)
    context = await inputs.coordinator.current(100, now=NOW)
    async with support.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER reject_source BEFORE INSERT ON support_original_sources "
            "BEGIN SELECT RAISE(ABORT,'Synthetic original source failure'); END"
        )
    with pytest.raises(aiosqlite.IntegrityError):
        await send(inputs, BODY, update=102, message=3)
    assert (await inputs.get(form.id, OWNER, now=NOW)).phase == FormPhase.MESSAGE
    assert (await inputs.coordinator.current(100, now=NOW)).id == context.id
    assert len(await sources(support)) == 1
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM support_messages") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0


async def test_schema14_upgrade_retains_saved_forms_without_guessing_original_ownership(tmp_path):
    database = Database(tmp_path / "schema14-originals.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:14]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    support = SupportRepository(database)
    receipt = await support.create(
        OWNER, "Retained old subject", BODY, source_key="legacy-body", now=NOW
    )
    async with database.transaction() as connection:
        await connection.execute(
            "INSERT INTO support_forms(id,actor_id,kind,phase,requires_admin,ticket_id,"
            "subject,origin_token,after_message_id,result_message_id,submitted_message_id,"
            "created_at,expires_at) VALUES(?,100,'create','saved',0,?,?,'old-origin',1,?,10,?,?)",
            (
                "a" * 32,
                receipt.ticket_id,
                "Retained old subject",
                receipt.message_id,
                to_timestamp(NOW),
                to_timestamp(NOW) + 3600_000_000,
            ),
        )
    await migrate(database)
    assert await sources(support) == []
    assert (await support.get(OWNER, receipt.ticket_id)).subject == "Retained old subject"
    assert (await support.history(OWNER, receipt.ticket_id))[0].body == BODY.body
