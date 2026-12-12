"""Complete ticket paging/search and exact per-actor public display receipts."""

from datetime import UTC, datetime, timedelta

import pytest

from sui_bot.content.models import RichText
from sui_bot.faq.editing.interaction import FEATURE, FaqInputs, cancel_context
from sui_bot.faq.editing.models import EditField, EditKind
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.support.directory_models import TicketFilter, TicketPosition
from sui_bot.support.models import Actor, Displayed, Payload, TicketUnavailable
from sui_bot.support.repository import SupportRepository
from sui_bot.users.models import TelegramIdentity
from sui_bot.users.repository import CustomerRepository

NOW = datetime(2026, 12, 12, tzinfo=UTC)
OWNER, OTHER = Actor(100), Actor(200)
ADMIN, SECOND_ADMIN = Actor(900, True), Actor(901, True)
TEXT = Payload(RichText("Public message"))


@pytest.fixture
async def support(tmp_path):
    database = Database(tmp_path / "directory.sqlite")
    await migrate(database)
    return SupportRepository(database)


async def create(support, actor=OWNER, *, username=None, subject="Connection"):
    return await support.create(
        actor, subject, TEXT, source_key="first", username=username, now=NOW
    )


async def reply(support, ticket_id, source_key, *, actor=OWNER, note=False):
    return await support.reply(actor, ticket_id, TEXT, source_key=source_key, note=note, now=NOW)


async def imported(
    support, identifier, *, user=None, status="closed", seconds=0, subject="History"
):
    timestamp = to_timestamp(NOW) + seconds * 1_000_000
    waiting = {"open": "admin", "answered": "user", "closed": "closed"}[status]
    async with support.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO support_tickets(id,user_id,username,status,waiting_for,subject,"
            "created_at,updated_at,closed_at) VALUES(?,?,'Snapshot',?,?,?,?,?,?)",
            (
                identifier,
                user or 1000 + identifier,
                status,
                waiting,
                subject,
                timestamp,
                timestamp,
                timestamp if status == "closed" else None,
            ),
        )


def identifiers(page):
    return [summary.ticket.id for summary in page.tickets]


def shown(*identifiers):
    return tuple(Displayed(identifier, 1) for identifier in identifiers)


async def test_empty_directory_and_ownership_apply_before_every_search_and_filter(support):
    assert not (await support.directory(ADMIN)).tickets
    first = await create(support)
    second = await create(support, OTHER)
    assert identifiers(await support.directory(OWNER)) == [first.ticket_id]
    assert identifiers(await support.directory(OTHER)) == [second.ticket_id]
    assert len((await support.directory(ADMIN)).tickets) == 2
    assert not (await support.directory(OWNER, query=f"#{second.ticket_id}")).tickets
    assert not (await support.directory(OWNER, selected=TicketFilter.CLOSED)).tickets


async def test_all_history_is_reachable_beyond_fifty_in_status_then_activity_order(support):
    expected = []
    for identifier in range(1, 66):
        status = ("open", "answered", "closed")[(identifier - 1) % 3]
        seconds = identifier % 4
        await imported(support, identifier, status=status, seconds=seconds)
        expected.append(((identifier - 1) % 3, -seconds, -identifier))
    expected_ids = [-item[2] for item in sorted(expected)]
    seen, after, lengths = [], None, []
    while True:
        page = await support.directory(ADMIN, after=after)
        seen.extend(identifiers(page))
        lengths.append(len(page.tickets))
        after = page.next_position
        if after is None:
            break
    assert seen == expected_ids
    assert lengths == [10, 10, 10, 10, 10, 10, 5]
    assert len(set(seen)) == 65


@pytest.mark.parametrize(
    "selected", [TicketFilter.OPEN, TicketFilter.ANSWERED, TicketFilter.CLOSED]
)
async def test_filter_and_subject_search_are_retained_across_every_keyset_page(support, selected):
    for identifier in range(1, 26):
        await imported(support, identifier, status=selected.value, subject="Matching history")
    await imported(support, 100, subject="Does not match")
    seen, after = [], None
    while True:
        page = await support.directory(ADMIN, selected=selected, query="matching", after=after)
        seen.extend(identifiers(page))
        after = page.next_position
        if after is None:
            break
    assert seen == list(range(25, 0, -1))


async def test_numbered_ticket_is_exact_while_bare_number_also_matches_owner_tgid(support):
    await imported(support, 100, user=300)
    await imported(support, 2, user=100)
    assert identifiers(await support.directory(ADMIN, query="#100")) == [100]
    assert identifiers(await support.directory(ADMIN, query="№100")) == [100]
    assert identifiers(await support.directory(ADMIN, query="100")) == [100, 2]
    assert identifiers(await support.directory(OWNER, query="100")) == [2]
    assert not (await support.directory(ADMIN, query="9" * 100)).tickets
    assert not (await support.directory(ADMIN, query="#0")).tickets


async def test_current_username_rename_and_removal_override_the_old_ticket_snapshot(support):
    receipt = await create(support, username="Old_name")
    customers = CustomerRepository(support.database)
    identity = TelegramIdentity(telegram_id=100, username="New_name", first_name="Customer")
    await customers.observe(identity, NOW)
    assert identifiers(await support.directory(ADMIN, query="@NEW_NAME")) == [receipt.ticket_id]
    assert not (await support.directory(ADMIN, query="@Old_name")).tickets
    row = (await support.directory(ADMIN)).tickets[0]
    assert row.current_username == "New_name"
    assert row.ticket.username == "Old_name"
    await customers.observe(
        identity.model_copy(update={"username": None}), NOW + timedelta(seconds=1)
    )
    assert not (await support.directory(ADMIN, query="@New_name")).tickets
    assert (await support.directory(ADMIN)).tickets[0].current_username is None


async def test_legacy_username_fallback_and_ambiguous_current_usernames_keep_all_results(support):
    await imported(support, 1)
    assert identifiers(await support.directory(ADMIN, query="@snapshot")) == [1]
    for identifier in (2, 3):
        await imported(support, identifier)
        await CustomerRepository(support.database).observe(
            TelegramIdentity(
                telegram_id=1000 + identifier, username="same_name", first_name="User"
            ),
            NOW,
        )
    assert identifiers(await support.directory(ADMIN, query="same_name")) == [3, 2]


async def test_subject_search_is_unicode_casefolded_literal_and_never_searches_messages(support):
    await imported(support, 10, subject="Связь с VPN, 100% _ready")
    receipt = await create(support, subject="Other subject")
    await support.reply(
        OWNER, receipt.ticket_id, Payload(RichText("Only-in-message")), source_key="body", now=NOW
    )
    assert identifiers(await support.directory(ADMIN, query="СВЯЗЬ")) == [10]
    assert identifiers(await support.directory(ADMIN, query="%")) == [10]
    assert identifiers(await support.directory(ADMIN, query="_ready")) == [10]
    assert not (await support.directory(ADMIN, query="Only-in-message")).tickets
    assert not (await support.directory(ADMIN, query="@связь")).tickets
    assert not (await support.directory(OWNER, query="' OR 1=1 --")).tickets


async def test_notes_and_displaying_do_not_reorder_public_activity(support):
    first = await create(support)
    second = await create(support, OTHER)
    before = await support.get(ADMIN, first.ticket_id)
    await support.reply(
        ADMIN, first.ticket_id, TEXT, source_key="note", note=True, now=NOW + timedelta(days=1)
    )
    await support.record_displayed(ADMIN, first.ticket_id, shown(first.message_id), now=NOW)
    assert (await support.get(ADMIN, first.ticket_id)).updated_at == before.updated_at
    assert identifiers(await support.directory(ADMIN)) == [second.ticket_id, first.ticket_id]


async def test_browsing_history_get_and_directory_never_mark_a_message_displayed(support):
    receipt = await create(support)
    assert await support.unseen(ADMIN, receipt.ticket_id) == 1
    await support.get(ADMIN, receipt.ticket_id)
    await support.history(ADMIN, receipt.ticket_id)
    page = await support.directory(ADMIN)
    assert page.tickets[0].unseen_messages == 1
    assert await support.unseen(ADMIN, receipt.ticket_id) == 1
    assert await support.unseen(OWNER, receipt.ticket_id) == 0


async def test_display_receipts_are_exact_idempotent_and_independent_for_each_administrator(
    support,
):
    receipt = await create(support)
    assert (
        await support.record_displayed(ADMIN, receipt.ticket_id, shown(receipt.message_id), now=NOW)
        == 1
    )
    assert (
        await support.record_displayed(
            ADMIN,
            receipt.ticket_id,
            shown(receipt.message_id, receipt.message_id),
            now=NOW + timedelta(hours=1),
        )
        == 0
    )
    assert await support.unseen(ADMIN, receipt.ticket_id) == 0
    assert await support.unseen(SECOND_ADMIN, receipt.ticket_id) == 1
    async with (
        support.database.connect() as connection,
        connection.execute("SELECT displayed_at FROM support_message_views") as cursor,
    ):
        assert (await cursor.fetchone())[0] == to_timestamp(NOW)


async def test_viewing_an_old_page_never_marks_new_or_unshown_messages_displayed(support):
    receipt = await create(support)
    for identifier in range(2, 29):
        await reply(support, receipt.ticket_id, f"user-{identifier}")
    older = await support.history(ADMIN, receipt.ticket_id, before=13)
    assert len(older) == 12
    await support.record_displayed(
        ADMIN,
        receipt.ticket_id,
        tuple(Displayed(message.id, message.content_revision) for message in older),
        now=NOW,
    )
    assert await support.unseen(ADMIN, receipt.ticket_id) == 16
    await reply(support, receipt.ticket_id, "new-after-old-page")
    assert await support.unseen(ADMIN, receipt.ticket_id) == 17
    latest = await support.history(ADMIN, receipt.ticket_id)
    await support.record_displayed(
        ADMIN,
        receipt.ticket_id,
        tuple(Displayed(message.id, message.content_revision) for message in latest),
        now=NOW,
    )
    assert await support.unseen(ADMIN, receipt.ticket_id) == 5


async def test_owner_counts_admin_replies_while_notes_and_own_messages_are_excluded(support):
    receipt = await create(support)
    answer = await reply(support, receipt.ticket_id, "admin", actor=ADMIN)
    await reply(support, receipt.ticket_id, "note", actor=ADMIN, note=True)
    assert await support.unseen(OWNER, receipt.ticket_id) == 1
    assert (await support.directory(OWNER)).tickets[0].unseen_messages == 1
    await support.record_displayed(OWNER, receipt.ticket_id, shown(answer.message_id), now=NOW)
    assert await support.unseen(OWNER, receipt.ticket_id) == 0
    assert await support.unseen(SECOND_ADMIN, receipt.ticket_id) == 1
    own = await create(support, ADMIN)
    assert await support.unseen(ADMIN, own.ticket_id) == 0


async def test_foreign_ticket_message_and_note_cannot_be_recorded_as_a_public_display(support):
    receipt = await create(support)
    foreign = await create(support, OTHER)
    note = await reply(support, receipt.ticket_id, "note", actor=ADMIN, note=True)
    own_display = shown(receipt.message_id)
    foreign_batch = shown(receipt.message_id, foreign.message_id)
    note_batch = shown(receipt.message_id, note.message_id)
    with pytest.raises(TicketUnavailable):
        await support.record_displayed(OTHER, receipt.ticket_id, own_display, now=NOW)
    with pytest.raises(TicketUnavailable):
        await support.record_displayed(ADMIN, receipt.ticket_id, foreign_batch, now=NOW)
    with pytest.raises(TicketUnavailable):
        await support.record_displayed(ADMIN, receipt.ticket_id, note_batch, now=NOW)
    assert await support.unseen(ADMIN, receipt.ticket_id) == 1
    assert await support.record_displayed(ADMIN, receipt.ticket_id, (), now=NOW) == 0
    with pytest.raises(TicketUnavailable):
        await support.unseen(OTHER, receipt.ticket_id)


@pytest.mark.parametrize("query", ["", " ", "x" * 129, "line\nbreak", "delete\x7f", "@"])
async def test_invalid_queries_are_rejected_without_affecting_tickets(support, query):
    await create(support)
    with pytest.raises(ValueError):
        await support.directory(ADMIN, query=query)
    assert len((await support.directory(ADMIN)).tickets) == 1


@pytest.mark.parametrize("limit", [0, -1, 11, True])
async def test_directory_size_is_bounded(support, limit):
    with pytest.raises(ValueError):
        await support.directory(ADMIN, limit=limit)


async def test_filter_cursor_and_display_ids_are_strict(support):
    receipt = await create(support)
    with pytest.raises(ValueError):
        await support.directory(ADMIN, selected="open")
    with pytest.raises(ValueError):
        TicketPosition(True, NOW, 1)
    naive = NOW.replace(tzinfo=None)
    with pytest.raises(ValueError):
        TicketPosition(0, naive, 1)
    with pytest.raises(ValueError):
        TicketPosition(0, NOW, 0)
    with pytest.raises(ValueError):
        await support.record_displayed(ADMIN, receipt.ticket_id, (True,), now=NOW)
    oversized = tuple(range(1, 14))
    with pytest.raises(ValueError):
        await support.record_displayed(ADMIN, receipt.ticket_id, oversized, now=NOW)


async def test_schema7_upgrade_preserves_support_and_current_faq_input(tmp_path):
    database = Database(tmp_path / "upgrade.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:7]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    support = SupportRepository(database)
    receipt = await create(support)
    before = await support.get(OWNER, receipt.ticket_id)
    inputs = InputCoordinator(database)
    inputs.register(FEATURE, cancel_context)
    draft = await FaqInputs(inputs).begin(
        900,
        EditKind.ROOT,
        entry_id=0,
        selected=EditField.BODY,
        after_message_id=10,
        origin_token="synthetic-origin",
        expected_revision=1,
        update_id=100,
        now=NOW,
    )
    input_before = await inputs.current(900, now=NOW)
    await migrate(database)
    assert await support.get(OWNER, receipt.ticket_id) == before
    assert await inputs.current(900, now=NOW) == input_before
    assert input_before.reference == draft.id
    assert await support.unseen(ADMIN, receipt.ticket_id) == 1
    assert identifiers(await support.directory(OWNER)) == [receipt.ticket_id]
