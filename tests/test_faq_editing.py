"""Draft recovery, stale input protection and exactly-once publication."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from sui_bot.content.models import Entity, RichText
from sui_bot.faq.editing.models import DraftUnavailable, EditField, EditKind, EditPhase
from sui_bot.faq.editing.repository import FaqEdits
from sui_bot.faq.models import EntryDraft, FaqConflict, FaqInvalid
from sui_bot.faq.queries import change_in
from sui_bot.faq.repository import FaqRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate

NOW = datetime(2026, 12, 12, tzinfo=UTC)
LATER = NOW + timedelta(hours=2)
BODY = RichText("🌐 Guide\ncode", (Entity("bold", 3, 5), Entity("pre", 9, 4, {"language": "py"})))


@pytest.fixture
async def edits(tmp_path: Path) -> FaqEdits:
    database = Database(tmp_path / "edits.sqlite")
    await migrate(database)
    return FaqEdits(database)


async def begin(edits, kind=EditKind.ROOT, **kwargs):
    return await edits.begin(
        10,
        kind,
        expected_revision=await FaqRepository(edits.database).current_revision(),
        now=NOW,
        **kwargs,
    )


async def preview(edits, value=BODY, message_id=101):
    captured = await edits.capture(10, message_id, value, now=NOW)
    assert captured is not None
    return captured


async def test_restart_retains_exact_formatting_target_and_origin_without_publication(edits):
    draft = await begin(edits, after_message_id=100, origin_token="original-navigation")
    assert draft.phase == EditPhase.INPUT
    draft = await preview(edits)
    reopened = FaqEdits(Database(edits.database.path))
    assert await reopened.get(draft.id, 10, now=NOW) == draft
    assert await reopened.active(10, now=NOW) == draft
    assert draft.body == BODY
    assert draft.origin_token == "original-navigation"
    assert (await FaqRepository(edits.database).get(0)).body.text == ""
    receipt = await reopened.save(draft.id, 10, draft.revision, now=NOW)
    assert receipt.entry_id == 0
    assert not receipt.replayed
    assert (await FaqRepository(edits.database).get(0)).body == BODY


async def test_message_watermark_ignores_old_and_duplicate_input_even_after_request(edits):
    draft = await begin(edits, after_message_id=100)
    assert await edits.capture(10, 100, BODY, now=NOW) is None
    draft = await preview(edits)
    assert await edits.capture(10, 102, RichText("unsolicited"), now=NOW) is None
    draft = await edits.request_input(
        draft.id, 10, draft.revision, EditField.BODY, after_message_id=99, now=NOW
    )
    assert draft.after_message_id == 101
    assert await edits.capture(10, 101, BODY, now=NOW) is None
    changed = await preview(edits, RichText("replacement"), message_id=102)
    assert changed.base_revision == 1
    assert changed.target_id == 0
    assert changed.body.text == "replacement"


async def test_new_draft_and_cancel_never_rebind_old_confirmation(edits):
    original = await begin(edits)
    old = await preview(edits)
    replacement = await begin(edits, after_message_id=200)
    with pytest.raises(DraftUnavailable):
        await edits.save(old.id, 10, old.revision, now=NOW)
    with pytest.raises(DraftUnavailable):
        await edits.get(original.id, 10, now=NOW)
    assert await edits.capture(10, 199, BODY, now=NOW) is None
    await edits.cancel_actor(10)
    assert await edits.active(10, now=NOW) is None
    with pytest.raises(DraftUnavailable):
        await edits.get(replacement.id, 10, now=NOW)
    assert await FaqRepository(edits.database).current_revision() == 1


async def test_new_draft_does_not_recapture_an_earlier_drafts_message(edits):
    await begin(edits)
    old = await preview(edits)
    draft = await begin(edits)
    assert draft.after_message_id == 101
    assert await edits.capture(10, 101, BODY, now=NOW) is None
    with pytest.raises(DraftUnavailable):
        await edits.cancel(old.id, 10, old.revision, now=NOW)
    assert (await edits.active(10, now=NOW)).id == draft.id
    await edits.cancel(draft.id, 10, draft.revision, now=NOW)
    assert await edits.active(10, now=NOW) is None


async def test_drafts_are_owner_bound_and_do_not_cross_administrators(edits):
    draft = await begin(edits)
    other = await edits.begin(20, EditKind.ROOT, expected_revision=1, now=NOW)
    assert await edits.capture(30, 101, BODY, now=NOW) is None
    with pytest.raises(DraftUnavailable):
        await edits.get(draft.id, 20, now=NOW)
    assert (await edits.active(20, now=NOW)).id == other.id
    assert (await edits.active(10, now=NOW)).id == draft.id


async def test_expired_input_rejected_but_saved_receipt_replays_after_expiry(edits):
    expired = await begin(edits)
    assert await edits.active(10, now=LATER) is None
    assert await edits.capture(10, 101, BODY, now=LATER) is None
    with pytest.raises(DraftUnavailable):
        await edits.get(expired.id, 10, now=LATER)
    await begin(edits)
    draft = await preview(edits)
    await edits.save(draft.id, 10, draft.revision, now=NOW)
    assert (await edits.save(draft.id, 10, draft.revision, now=LATER)).replayed
    wrong_revision = draft.revision + 1
    with pytest.raises(DraftUnavailable):
        await edits.save(draft.id, 10, wrong_revision, now=LATER)
    assert await FaqRepository(edits.database).current_revision() == 2


async def test_create_link_requires_url_then_concurrent_confirmation_creates_once(edits):
    await begin(edits, EditKind.CREATE_LINK, selected=EditField.TITLE)
    draft = await preview(edits, RichText("Guide"))
    with pytest.raises(ValueError, match="requires a URL"):
        await edits.save(draft.id, 10, draft.revision, now=NOW)
    draft = await edits.request_input(
        draft.id, 10, draft.revision, EditField.URL, after_message_id=101, now=NOW
    )
    draft = await preview(edits, RichText("https://example.test/guide"), 102)
    results = await asyncio.gather(
        *(edits.save(draft.id, 10, draft.revision, now=NOW) for _ in range(5))
    )
    assert len({item.entry_id for item in results}) == 1
    assert sum(not item.replayed for item in results) == 1
    page = await FaqRepository(edits.database).page()
    assert page.total_children == 1
    assert page.children[0].url == "https://example.test/guide"
    assert page.revision == 2


async def test_failed_receipt_write_rolls_back_published_content_and_revision(edits):
    await begin(edits, EditKind.CREATE_PAGE, selected=EditField.TITLE)
    draft = await preview(edits, RichText("New article"))
    async with edits.database.transaction() as connection:
        await connection.execute(
            "CREATE TRIGGER fail_receipt BEFORE UPDATE OF phase ON faq_edit_drafts "
            "WHEN NEW.phase='saved' BEGIN SELECT RAISE(ABORT,'simulated receipt failure'); END"
        )
    with pytest.raises(FaqInvalid):
        await edits.save(draft.id, 10, draft.revision, now=NOW)
    page = await FaqRepository(edits.database).page()
    assert page.total_children == 0
    assert page.revision == 1
    assert await edits.get(draft.id, 10, now=NOW) == draft
    async with edits.database.transaction() as connection:
        await connection.execute("DROP TRIGGER fail_receipt")
        async with connection.execute("SELECT COUNT(*) FROM content") as cursor:
            assert (await cursor.fetchone())[0] == 2
    receipt = await edits.save(draft.id, 10, draft.revision, now=NOW)
    assert not receipt.replayed
    assert (await FaqRepository(edits.database).page()).total_children == 1


async def test_other_administrator_change_blocks_stale_save_without_discarding_draft(edits):
    await begin(edits)
    draft = await preview(edits)
    faq = FaqRepository(edits.database)
    await faq.set_root(RichText("Other edit"), expected_revision=1, now=NOW)
    with pytest.raises(FaqConflict):
        await edits.save(draft.id, 10, draft.revision, now=NOW)
    assert (await faq.get(0)).body.text == "Other edit"
    assert await edits.get(draft.id, 10, now=NOW) == draft
    with pytest.raises(FaqConflict):
        await edits.begin(10, EditKind.ROOT, expected_revision=1, now=NOW)
    assert await edits.get(draft.id, 10, now=NOW) == draft


async def test_update_keeps_target_parent_visibility_and_preserves_empty_body(edits):
    faq = FaqRepository(edits.database)
    parent = await faq.create(0, EntryDraft("Parent"), expected_revision=1, now=NOW)
    entry = await faq.create(
        parent.id, EntryDraft("Hidden", BODY, enabled=False), expected_revision=2, now=NOW
    )
    await begin(edits, EditKind.UPDATE, entry_id=entry.id, selected=EditField.TITLE)
    draft = await preview(edits, RichText("Renamed"))
    draft = await edits.empty_body(draft.id, 10, draft.revision, now=NOW)
    receipt = await edits.save(draft.id, 10, draft.revision, now=NOW)
    changed = await faq.get(entry.id, hidden=True)
    assert receipt.entry_id == entry.id
    assert changed.parent_id == parent.id
    assert changed.title == "Renamed"
    assert not changed.enabled
    assert changed.body == RichText("")


async def test_invalid_input_leaves_same_prompt_and_published_tree_unchanged(edits):
    draft = await begin(edits, EditKind.CREATE_PAGE, selected=EditField.TITLE)
    invalid = RichText("\n")
    with pytest.raises(ValueError):
        await edits.capture(10, 101, invalid, now=NOW)
    assert await edits.get(draft.id, 10, now=NOW) == draft
    title = await preview(edits, RichText("Page"))
    with pytest.raises(ValueError):
        await edits.request_input(
            title.id, 10, title.revision, EditField.URL, after_message_id=101, now=NOW
        )
    assert await edits.get(draft.id, 10, now=NOW) == title
    with pytest.raises(DraftUnavailable):
        await edits.empty_body(title.id, 10, draft.revision, now=NOW)


async def test_root_empty_body_is_an_explicit_publishable_value(edits):
    draft = await begin(edits)
    draft = await edits.empty_body(draft.id, 10, draft.revision, now=NOW)
    await edits.save(draft.id, 10, draft.revision, now=NOW)
    assert (await FaqRepository(edits.database).get(0)).body == RichText("")
    assert await edits.active(10, now=NOW) is None


async def test_schema_four_upgrade_preserves_existing_tree_and_is_repeatable(tmp_path):
    database = Database(tmp_path / "upgrade.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:4]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    faq = FaqRepository(database)
    entry = await faq.create(0, EntryDraft("Existing", BODY), expected_revision=1, now=NOW)
    await migrate(database)
    await migrate(database)
    assert await faq.get(entry.id) == entry
    assert await faq.current_revision() == 2
    assert await FaqEdits(database).active(10, now=NOW) is None


async def test_revision_guard_cannot_be_used_outside_transaction(edits):
    async with edits.database.connect() as connection:
        with pytest.raises(RuntimeError, match="existing transaction"):
            async with change_in(connection, 1):
                pass


@pytest.mark.parametrize(
    "kwargs",
    [
        {"actor_id": 0},
        {"kind": "root"},
        {"selected": "body"},
        {"selected": EditField.TITLE},
        {"origin_token": ""},
        {"origin_token": "x" * 129},
        {"kind": EditKind.UPDATE},
        {"kind": EditKind.CREATE_PAGE, "selected": EditField.URL},
    ],
)
async def test_invalid_begin_keeps_previous_draft(edits, kwargs):
    original = await begin(edits)
    values = {"actor_id": 10, "kind": EditKind.ROOT, "expected_revision": 1, "now": NOW}
    values.update(kwargs)
    with pytest.raises(ValueError):
        await edits.begin(**values)
    assert await edits.get(original.id, 10, now=NOW) == original


async def test_page_link_types_are_fixed_during_editing_and_url_input_is_validated(edits):
    faq = FaqRepository(edits.database)
    entry = await faq.create(0, EntryDraft("Page"), expected_revision=1, now=NOW)
    with pytest.raises(ValueError):
        await begin(edits, entry_id=entry.id)
    with pytest.raises(ValueError):
        await begin(edits, EditKind.UPDATE, entry_id=entry.id, selected=EditField.URL)
    await begin(edits, EditKind.UPDATE, entry_id=entry.id, selected=EditField.TITLE)
    draft = await preview(edits, RichText("New title"))
    with pytest.raises(ValueError):
        await edits.request_input(
            draft.id, 10, draft.revision, EditField.URL, after_message_id=101, now=NOW
        )
    with pytest.raises(ValueError):
        await edits.request_input(
            draft.id, 10, draft.revision, "body", after_message_id=101, now=NOW
        )
    link = await faq.create(
        0, EntryDraft("Link", url="https://example.test"), expected_revision=2, now=NOW
    )
    with pytest.raises(ValueError):
        await begin(edits, EditKind.CREATE_PAGE, entry_id=link.id)
    await begin(edits, EditKind.UPDATE, entry_id=link.id, selected=EditField.URL)
    invalid = RichText("https://invalid.example.test destination.test")
    with pytest.raises(ValueError):
        await edits.capture(10, 102, invalid, now=NOW)
    draft = await preview(edits, RichText("tg://resolve?domain=example"), 103)
    await edits.save(draft.id, 10, draft.revision, now=NOW)
    assert (await faq.get(link.id)).url == "tg://resolve?domain=example"


@pytest.mark.parametrize("draft_id", ["", "x" * 32, "a" * 32, "A" * 32])
async def test_malformed_and_unknown_draft_ids_have_same_owner_safe_failure(edits, draft_id):
    with pytest.raises(DraftUnavailable):
        await edits.get(draft_id, 10, now=NOW)
