"""Bot schema35 preserves prior snapshots and mappings without guessing native identities."""

import aiosqlite
import pytest

from sui_bot.catalog.binding.interaction import FEATURE, GroupBindings
from sui_bot.catalog.binding.store import cancel_context
from sui_bot.interaction.repository import InputCoordinator
from sui_bot.storage import migrations
from sui_bot.storage.database import Database
from tests.support.order_ledger import OrderLedger
from tests.test_catalog_editing import source
from tests.test_catalog_group_binding import Reader
from tests.test_orders import NOW, order_setup, reserve


async def rows(database, query):
    async with database.connect() as connection, connection.execute(query) as cursor:
        return [tuple(row) for row in await cursor.fetchall()]


async def predecessor(tmp_path, monkeypatch):
    with monkeypatch.context() as legacy:
        legacy.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:34])
        data = await order_setup(tmp_path / "schema34.sqlite")
    order = await reserve(data)
    origin = await source(data.database)
    async with data.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO catalog_group_bindings VALUES('example','old-panel','old-profile',1,1)"
        )
        await connection.execute(
            "INSERT INTO catalog_binding_forms(id,actor_id,origin_token,offer_key,"
            "base_revision,panel_id,profile_json,phase,expires_at,saved_from_revision) "
            "VALUES(?,100,?,'example',2,'old-panel',?,'saved',1,1)",
            ("e" * 32, origin.token, '{"name":"Historical display only","id":"old-profile"}'),
        )
    return data, order, origin


async def test_schema35_retains_prior_rows_snapshots_checksums_and_exact_new_names(
    tmp_path, monkeypatch
):
    data, order, origin = await predecessor(tmp_path, monkeypatch)
    retained = {
        table: await rows(data.database, "SELECT * FROM " + table)
        for table in ("catalog_group_bindings", "catalog_binding_forms", "commercial_orders")
    }
    before = await rows(data.database, "SELECT * FROM schema_migrations ORDER BY version")
    await migrations.migrate(data.database)
    await migrations.migrate(data.database)
    after = await rows(data.database, "SELECT * FROM schema_migrations ORDER BY version")
    assert after[:34] == before
    for table, expected in retained.items():
        assert await rows(data.database, "SELECT * FROM " + table) == expected
    assert await OrderLedger(Database(data.database.path)).get(order.id, data.customer) == order
    inputs = InputCoordinator(data.database)
    inputs.register(FEATURE, cancel_context)
    reader = Reader()
    name = " Group Ω / " + "g" * 180
    reader.group = reader.group.model_copy(update={"name": name})
    groups = GroupBindings(inputs, reader, "primary", clock=lambda: NOW)
    # Old opaque profile IDs are not mistaken for native group names.
    assert await groups.binding("example") is None
    form = await groups.begin(origin, "example", 2, name, 1)
    await groups.save(form.id, 100, form.revision, 2)
    assert (await groups.binding("example")).group_name == name
    assert (await groups.binding("example")).group_fingerprint == reader.group.fingerprint()
    assert (
        await rows(data.database, "SELECT * FROM catalog_group_bindings")
        == retained["catalog_group_bindings"]
    )
    async with (
        data.database.connect() as connection,
        connection.execute("PRAGMA integrity_check") as cursor,
    ):
        assert (await cursor.fetchone())[0] == "ok"


async def test_failed_schema35_rolls_back_all_new_tables_then_retry_preserves_prior_data(
    tmp_path, monkeypatch
):
    data, order, _ = await predecessor(tmp_path, monkeypatch)
    before = await rows(data.database, "SELECT * FROM schema_migrations ORDER BY version")
    native = migrations.MIGRATIONS[34]
    failing = migrations.Migration(35, native.statements + ("INVALID SQL",))
    with monkeypatch.context() as failure:
        failure.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:34] + (failing,))
        with pytest.raises(aiosqlite.OperationalError):
            await migrations.migrate(data.database)
    assert await rows(data.database, "SELECT * FROM schema_migrations ORDER BY version") == before
    assert (
        await rows(
            data.database, "SELECT name FROM sqlite_master WHERE name LIKE 'catalog_native_%'"
        )
        == []
    )
    await migrations.migrate(data.database)
    assert await OrderLedger(data.database).get(order.id, data.customer) == order
