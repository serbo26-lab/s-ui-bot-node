"""Schema 16 upgrade keeps existing identities, content, support and pending screens."""

from sui_bot.catalog.models import OfferMetadata, PeriodTerms
from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.navigation.callbacks import callback_data
from sui_bot.navigation.models import ViewState
from sui_bot.navigation.repository import NavigationRepository
from sui_bot.storage.database import Database
from sui_bot.storage.migrations import MIGRATIONS, migrate
from sui_bot.support.models import Actor, Payload
from sui_bot.support.repository import SupportRepository
from sui_bot.telegram.screen_receipts import ScreenReceipts
from sui_bot.users.repository import CustomerRepository
from tests.support.catalog_ledger import CatalogDrafts
from tests.test_catalog_drafts import NOW
from tests.test_customers import identity


async def test_upgrade_preserves_schema16_records_and_new_drafts_survive_rerun(tmp_path):
    database = Database(tmp_path / "schema16.sqlite")
    async with database.transaction() as connection:
        await connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY,checksum TEXT NOT NULL)"
        )
        for migration in MIGRATIONS[:16]:
            for statement in migration.statements:
                await connection.execute(statement)
            await connection.execute(
                "INSERT INTO schema_migrations VALUES(?,?)", (migration.version, migration.checksum)
            )
    content = ContentRepository(database)
    body = RichText("Retained text", (Entity("bold", 0, 8),))
    await content.seed({"example.retained": body, "example.deleted": RichText("")})
    await content.delete("example.deleted", 1)
    customer = await CustomerRepository(database).observe(identity(), NOW)
    support = SupportRepository(database)
    receipt = await support.create(
        Actor(100), "Retained ticket", Payload(body), source_key="old", now=NOW
    )
    before = await support.history(Actor(100), receipt.ticket_id)
    navigation = NavigationRepository(database)
    view = await navigation.create(
        1, 1, ViewState(route="example.retained", actions={"refresh": {}}), now=NOW
    )
    await ScreenReceipts(database).bind(view, 10, now=NOW, administrator=True)
    await migrate(database)
    assert await CustomerRepository(database).get(100) == customer
    assert await content.get("example.retained") == body
    assert await support.history(Actor(100), receipt.ticket_id) == before
    resolved = await navigation.resolve(callback_data(view.token, "refresh"), 1, 1, 10, now=NOW)
    assert resolved.view.token == view.token
    async with database.connect() as connection:
        async with connection.execute(
            "SELECT phase FROM screen_presentations WHERE view_token=?", (view.token,)
        ) as cursor:
            assert (await cursor.fetchone())[0] == "pending"
        async with connection.execute(
            "SELECT deleted FROM content WHERE key='example.deleted'"
        ) as cursor:
            assert (await cursor.fetchone())[0] == 1
    drafts = CatalogDrafts(database)
    await drafts.create("synthetic", OfferMetadata(title="New draft"), now=NOW)
    await drafts.add_period(
        "synthetic",
        "monthly",
        PeriodTerms(days=30, price_minor=10000, quota_bytes=None),
        expected_revision=1,
        now=NOW,
    )
    expected = await drafts.get("synthetic")
    await migrate(database)
    assert await drafts.get("synthetic") == expected
