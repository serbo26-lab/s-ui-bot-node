"""Failed/cancelled startup and context exit retain owned resource cleanup."""

import asyncio
from unittest.mock import patch

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.payments.runtime.http import CallbackServer
from sui_bot.payments.runtime.lifecycle import PaymentRuntime, payment_runtime
from sui_bot.payments.runtime.settings import PaymentRuntimeSettings
from tests.invoice_fixtures import issuance as issuance
from tests.test_orders import orders as orders
from tests.test_payment_runtime_lifecycle import options
from tests.test_platega_client import settings as settings


async def test_cancelled_start_cleans_up_the_created_client_and_pending_listener(
    issuance, settings, monkeypatch
):
    entered, closed = asyncio.Event(), asyncio.Event()
    created = []

    def client(*args, **kwargs):
        value = PlategaClient(*args, **kwargs)
        created.append(value)
        return value

    async def waiting(server):
        entered.set()
        await asyncio.Future()

    async def stopped(server):
        closed.set()

    monkeypatch.setattr(CallbackServer, "start", waiting)
    monkeypatch.setattr(CallbackServer, "stop", stopped)
    runtime = PaymentRuntime(options(settings), issuance.orders.database)
    with patch("sui_bot.payments.runtime.lifecycle.PlategaClient", client):
        task = asyncio.create_task(runtime.start())
        await asyncio.wait_for(entered.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert closed.is_set()
    assert created[0]._http.is_closed
    assert runtime.stack is None
    assert runtime.worker is None


async def test_context_body_failure_closes_resources_and_preserves_the_original_error(
    issuance, settings
):
    configuration = PaymentRuntimeSettings(provider=settings)
    marker = RuntimeError("synthetic body failure")
    # No references are issued, so this explicitly enabled poll-only context has no HTTP work.
    with pytest.raises(RuntimeError) as caught:
        async with payment_runtime(configuration, issuance.orders.database) as runtime:
            client, worker = runtime.client, runtime.worker
            raise marker
    assert caught.value is marker
    assert client._http.is_closed
    assert worker.task is None
    assert runtime.stack is None


async def test_stop_still_closes_client_when_another_cleanup_callback_fails(issuance, settings):
    runtime = PaymentRuntime(
        PaymentRuntimeSettings(provider=settings),
        issuance.orders.database,
        transport=httpx.MockTransport(lambda request: pytest.fail("Unexpected provider request")),
    )
    await runtime.start()
    client, worker = runtime.client, runtime.worker
    original = worker.stop

    async def failed_stop():
        await original()
        raise RuntimeError("synthetic cleanup error")

    # ExitStack callbacks are registered at startup; add a failing later cleanup to the same stack.
    runtime.stack.push_async_callback(failed_stop)
    with pytest.raises(RuntimeError, match="synthetic cleanup error"):
        await runtime.stop()
    assert client._http.is_closed
    assert worker.task is None
    assert runtime.stack is None


@pytest.mark.parametrize("mode", ["missing", "invalid"])
async def test_bad_credential_files_do_not_expose_paths_or_contents_on_startup(
    issuance, settings, mode
):
    if mode == "missing":
        settings.secret_file.unlink()
    else:
        settings.secret_file.write_text("synthetic-sensitive-invalid secret")
    runtime = PaymentRuntime(PaymentRuntimeSettings(provider=settings), issuance.orders.database)
    with pytest.raises(RuntimeError, match="credential configuration is unavailable") as error:
        await runtime.start()
    assert str(settings.secret_file) not in str(error.value)
    assert "synthetic-sensitive-invalid" not in str(error.value)
    assert error.value.__suppress_context__
    assert runtime.stack is None
    assert runtime.client is None
