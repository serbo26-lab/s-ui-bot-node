"""Both adapter modes use a disposable loopback panel and synthetic clients."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from aiohttp import web

from sui_bot.catalog.binding.maintenance import preserve
from sui_bot.external_sources.application import ApplySources
from sui_bot.external_sources.models import Assignment, Definition, SourceInput
from sui_bot.external_sources.repository import SourceCatalog
from sui_bot.external_sources.trust import SourceTrust
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client import NativePanelClient
from sui_bot.prototype.composition import compose
from sui_bot.trials.history import TrialHistory
from sui_bot.trials.issuance import TrialIssuance
from sui_bot.trials.pruning import PruneTrials
from tests.stand.test_native_runtime import HOST, LINK
from tests.stand.test_native_runtime import local_panel as local_panel
from tests.support.telegram_app import create_harness
from tests.trial_fixtures import offer

EXTRA = LINK.replace("192.0.2.2", "192.0.2.3")


def workers(app, kind):
    result = []
    for handler in app.dispatcher.startup.handlers:
        worker = getattr(handler.callback, "__self__", None)
        if isinstance(worker, kind):
            result.append(worker)
    return result


@pytest.fixture
async def runtime(tmp_path, local_panel):
    settings, trust, _ = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        app = await create_harness(tmp_path, panel=panel)
        try:
            await offer(app.database, "example")
            async with app.database.transaction() as conn:
                await conn.execute("UPDATE catalog_native_group_bindings SET group_name='Example'")
            yield app, panel
        finally:
            await app.bot.session.close()


async def test_real_native_zero_pair_and_shared_totals(local_panel):
    settings, trust, _ = local_panel
    async with NativePanelClient(
        settings, transport=httpx.AsyncHTTPTransport(verify=trust)
    ) as panel:
        original = await panel.client(1)
        await panel.edit_access(
            preserve(original, original.group).model_copy(update={"reset": True})
        )
        zero = await panel.client(1)
        assert (zero.up, zero.down, zero.total_up, zero.total_down) == (0, 0, 4, 6)
        move = preserve(zero, "Destination")
        before = await panel.linked_client(1)
        if settings.conditional_client_writes:
            await panel.edit_access(move)
            assert await panel.linked_client(1) == before.model_copy(
                update={"group": "Destination"}
            )
        else:
            with pytest.raises(PanelError, match="native_preservation_unavailable"):
                await panel.edit_access(move)
            assert await panel.linked_client(1) == before
        assert before.links == [{"type": "external", "uri": LINK}]


async def assign(catalog, value):
    now = datetime.now(UTC)
    key = await catalog.add(value, revision=(await catalog.read()).revision, now=now)
    await catalog.edit(
        key,
        Definition(**value.model_dump(), assignment=Assignment(offer_keys=("example",))),
        revision=(await catalog.read()).revision,
        now=now,
    )
    return key


@pytest.fixture
async def loopback_feed(unused_tcp_port):
    async def feed(request):
        return web.Response(text=LINK)

    app = web.Application()
    app.router.add_get("/sample", feed)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        await web.TCPSite(runner, HOST, unused_tcp_port).start()
        yield f"http://{HOST}:{unused_tcp_port}/sample"
    finally:
        await runner.cleanup()


async def test_real_guarded_source_merge_conflict_and_revocation(runtime, loopback_feed):
    app, panel = runtime
    # The raw fixture predates node bindings. Let the ordinary native save
    # resolve its group assignments before testing a links-only change.
    original = await panel.linked_client(1)
    current = await panel.client(1)
    await panel.edit_access(preserve(current, current.group))
    assert await panel.linked_client(1) == original
    catalog = SourceCatalog(app.database)
    extra = {"type": "external", "uri": EXTRA}
    native = {"type": "sub", "uri": loopback_feed}
    text_id = await assign(
        catalog,
        SourceInput(name="Keys", kind="text", delivery="links", links=(*original.links, extra)),
    )
    sub_id = await assign(
        catalog,
        SourceInput(
            name="Feed", kind="url", delivery="sub", source_url=loopback_feed, links=(native,)
        ),
    )
    policy = SourceTrust(native_feeds=(loopback_feed,))
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel, source_trust=policy)
    if not panel.settings.conditional_client_writes:
        assert not workers(app, ApplySources)
        assert await panel.linked_client(1) == original
        return

    (worker,) = workers(app, ApplySources)
    reviewed = await panel.client_for_save(1)
    concurrent = dict(extra, uri=LINK + "2", remark="manual")
    manual = [*original.links, concurrent]
    await panel.save_current(reviewed, "links", manual)
    with pytest.raises(PanelError) as conflict:
        await panel.save_current(reviewed, "links", [])
    assert conflict.value.status == 412
    assert await panel.linked_client(1) == original.model_copy(update={"links": manual})

    await worker.scan()
    expected = [*manual, dict(extra, remark=f"bot_external_source:{text_id}")]
    active = [*expected, dict(native, remark=f"bot_external_source:{sub_id}")]
    assert await panel.linked_client(1) == original.model_copy(update={"links": active})
    # Recompose with the private approval removed. Keep the separately assigned key.
    app.dispatcher = compose(app.bot, app.database, app.settings, panel=panel)
    (restarted,) = workers(app, ApplySources)
    await restarted.scan()
    assert await panel.linked_client(1) == original.model_copy(update={"links": expected})
    await catalog.remove(text_id, revision=(await catalog.read()).revision, now=datetime.now(UTC))
    await restarted.scan()
    await restarted.scan()
    assert await panel.linked_client(1) == original.model_copy(update={"links": manual})


async def test_real_native_trial_cleanup_after_expiry_observation(runtime):
    app, panel = runtime
    await app.text("/start")
    original = await panel.clients()
    now = datetime.now(UTC)
    issued = await TrialIssuance(
        app.database,
        panel,
        panel.settings.key,
        app.settings.is_allowed_test_actor,
        clock=lambda: now - timedelta(days=21),
    ).issue(1)
    assert len(await panel.clients()) == len(original) + 1
    cleanup = workers(app, PruneTrials)
    if not panel.settings.conditional_client_writes:
        assert not cleanup
        return
    (worker,) = cleanup
    await worker.scan()
    assert (await panel.client(issued.client_id)).id == issued.client_id
    await TrialHistory(app.database, panel, panel.settings.key).observe(now=now)
    await worker.scan()
    await worker.scan()
    assert await panel.clients() == original
