"""Schema 15 pending delivery keeps explicit ownership without a fictional success."""

import json

from aiogram.methods import EditMessageText

from sui_bot.content.models import RichText
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.delivery import store
from sui_bot.telegram.delivery.requests import freeze
from sui_bot.telegram.screen_receipts import ScreenReceipts
from sui_bot.telegram.support.params import ADMIN_HISTORY, HistoryParams
from tests.test_support_publication import NOW


async def test_schema15_pending_history_carries_ownership_into_an_uncertain_compact_screen(
    tmp_path,
):
    database = Database(tmp_path / "schema15-screen-receipts.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:15]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    support = SupportRepository(database)
    receipt = await support.create(
        Actor(100),
        "Retained subject",
        Payload(RichText("Retained original body")),
        source_key="old-pending-screen",
        now=NOW,
    )
    navigation = NavigationRepository(database)
    state = ViewState(
        route=ADMIN_HISTORY, params=HistoryParams(ticket_id=receipt.ticket_id).model_dump()
    )
    options = {"now": NOW, "requires_admin": True, "administrator": True}
    original = await navigation.create(900, 900, state, **options)
    await navigation.bind(original.token, 900, 900, 10, now=NOW, administrator=True)
    pending = await navigation.create(900, 900, state, **options)
    footer = await navigation.create(900, 900, state, **options)
    method = freeze(EditMessageText(chat_id=900, message_id=10, text="Retained pending edit"), 900)
    async with database.transaction() as connection:
        primary = await store.enqueue(
            connection, "support.presentation", pending.token + ":primary", 900, [method], NOW
        )
        fallback = await store.enqueue(
            connection, "support.presentation", pending.token + ":fallback", 900, [method], NOW
        )
        await connection.execute(
            "INSERT INTO support_presentations(view_token,footer_token,actor_id,ticket_id,"
            "original_message_id,requires_admin,phase,primary_job,fallback_job,markup_json,"
            "displayed_json,replaces_token) VALUES(?,?,900,?,10,1,'primary',?,?,?,? ,?)",
            (
                pending.token,
                footer.token,
                receipt.ticket_id,
                primary.id,
                fallback.id,
                json.dumps({"inline_keyboard": []}),
                json.dumps([[receipt.message_id, 1]]),
                original.token,
            ),
        )
    await navigation.bind(pending.token, 900, 900, 10, now=NOW, administrator=True)
    await migrate(database)
    async with (
        database.connect() as connection,
        connection.execute(
            "SELECT actor_id,message_id,phase,created_at,completed_at "
            "FROM screen_presentations WHERE view_token=?",
            (pending.token,),
        ) as cursor,
    ):
        assert tuple(await cursor.fetchone()) == (900, 10, "pending", to_timestamp(NOW), None)
    compact = await navigation.create(900, 900, ViewState(route="admin.example.profile"), **options)
    await ScreenReceipts(database).bind(compact, 10, now=NOW, administrator=True)
    async with (
        database.connect() as connection,
        connection.execute(
            "SELECT source_token FROM screen_replacement_sources WHERE view_token=?",
            (compact.token,),
        ) as cursor,
    ):
        assert {row[0] for row in await cursor.fetchall()} == {original.token, pending.token}
    async with database.connect() as connection:
        assert (await store.job(connection, primary.id)).phase == "ready"
    assert (await support.history(Actor(100), receipt.ticket_id))[
        0
    ].body.text == "Retained original body"
