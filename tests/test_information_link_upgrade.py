"""Direct schema-22 upgrade keeps explicit visibility, links and published native descriptions."""

from sui_bot.content.models import Entity, RichText
from sui_bot.content.repository import ContentRepository
from sui_bot.information.models import LinkValue, Visibility
from sui_bot.information.repository import InformationRepository
from sui_bot.storage import migrations
from sui_bot.storage.database import Database


async def test_link_form_schema_does_not_reset_information_or_seed_public_documents(
    tmp_path, monkeypatch
):
    database = Database(tmp_path / "schema22.sqlite")
    with monkeypatch.context() as old:
        old.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:22])
        await migrations.migrate(database)
    repository = InformationRepository(database)
    visibility = Visibility(enabled=True, feedback_enabled=False)
    await repository.configure(visibility, expected_revision=1)
    value = LinkValue(label="Existing document", url="https://documents.example.test/document")
    await repository.add(value, expected_revision=2)
    content = ContentRepository(database)
    description = RichText("Existing description", (Entity("italic", 0, 8),))
    await content.seed({"information.body": description, "welcome": RichText("")})
    before = await repository.get()
    await migrations.migrate(database)
    await migrations.migrate(database)
    assert await repository.get() == before
    assert await content.get("information.body") == description
    assert await content.get("welcome") == RichText("")
    async with (
        database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM information_link_forms") as cursor,
    ):
        assert (await cursor.fetchone())[0] == 0
