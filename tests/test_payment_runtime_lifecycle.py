"""Explicit native runtime lifecycle keeps one credential snapshot and closes resources."""

import asyncio
from contextlib import AsyncExitStack
from unittest.mock import patch

import aiohttp
import httpx
import pytest
from aiohttp.test_utils import unused_port

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.payments.runtime.lifecycle import PaymentRuntime
from sui_bot.payments.runtime.settings import (
    CallbackHTTPSettings,
    PaymentRuntimeSettings,
    ReconciliationWorkerSettings,
)
from tests.callback_fixtures import encoded_callback
from tests.invoice_fixtures import issuance as issuance
from tests.invoice_fixtures import issue
from tests.payment_runtime_fixtures import HEADERS
from tests.recovery_fixtures import claim
from tests.test_orders import orders as orders
from tests.test_payment_evidence import PaymentUnavailable
from tests.test_platega_client import MERCHANT, SECRET, TRANSACTION
from tests.test_platega_client import settings as settings


def options(settings, *, port=None):
    return PaymentRuntimeSettings(
        provider=settings,
        http=CallbackHTTPSettings(port=port if port is not None else unused_port()),
        worker=ReconciliationWorkerSettings(interval_seconds=1, batch_size=2),
    )


async def paid_receipt(issuance):
    while True:
        try:
            receipt = await issuance.payments.receipt(issuance.order.id, issuance.orders.customer)
        except PaymentUnavailable:
            receipt = None
        if receipt is not None:
            return receipt
        await asyncio.sleep(0.02)


def provider_response(issuance):
    return httpx.Response(
        200,
        json={
            "id": TRANSACTION,
            "mechantId": MERCHANT,
            "payload": issuance.prepared.request.payload,
            "status": "CONFIRMED",
            "paymentDetails": {"amount": 90, "currency": "RUB"},
        },
    )


async def test_http_and_worker_recover_an_unknown_invoice_end_to_end_and_close(issuance, settings):
    await claim(issuance, unknown=True)
    configuration = options(settings)
    requests = []

    def handle(request):
        requests.append(request)
        assert request.method == "GET"
        assert request.headers["X-Secret"] == SECRET
        return provider_response(issuance)

    runtime = PaymentRuntime(
        configuration, issuance.orders.database, transport=httpx.MockTransport(handle)
    )
    assert runtime.client is runtime.worker is runtime.server is None
    await runtime.start()
    client, worker, server = runtime.client, runtime.worker, runtime.server
    try:
        assert requests == []
        async with aiohttp.ClientSession() as session:
            url = f"http://{configuration.http.bind_host}:{configuration.http.port}{configuration.http.path}"
            async with session.post(url, data=encoded_callback(), headers=HEADERS) as response:
                assert response.status == 200
                assert await response.read() == b""
        receipt = await asyncio.wait_for(paid_receipt(issuance), timeout=5)
        assert receipt.evidence.order_amount_minor == 9000
        assert len(requests) == 1
    finally:
        await runtime.stop()
    assert client._http.is_closed
    assert worker.task is None
    assert server.runner is None
    assert runtime.stack is None
    await runtime.stop()


async def test_poll_only_configuration_opens_no_listener_and_reads_issued_money(issuance, settings):
    await issue(issuance)
    configuration = PaymentRuntimeSettings(provider=settings)
    runtime = PaymentRuntime(
        configuration,
        issuance.orders.database,
        transport=httpx.MockTransport(lambda request: provider_response(issuance)),
    )
    try:
        await runtime.start()
        assert runtime.server is None
        receipt = await asyncio.wait_for(paid_receipt(issuance), timeout=3)
        assert receipt.evidence.order_amount_minor == 9000
    finally:
        await runtime.stop()


async def test_start_reads_one_credential_snapshot_and_does_not_reread_rotated_files(
    issuance, settings, monkeypatch
):
    await claim(issuance, unknown=True)
    configuration = options(settings)
    reads = []
    original = type(settings).credentials

    def credentials(value):
        reads.append(True)
        return original(value)

    monkeypatch.setattr(type(settings), "credentials", credentials)
    transport = httpx.MockTransport(lambda request: provider_response(issuance))
    runtime = PaymentRuntime(configuration, issuance.orders.database, transport=transport)
    try:
        await runtime.start()
        settings.secret_file.write_text("synthetic-rotated-secret")
        async with aiohttp.ClientSession() as session:
            url = f"http://{configuration.http.bind_host}:{configuration.http.port}{configuration.http.path}"
            async with session.post(url, data=encoded_callback(), headers=HEADERS) as response:
                assert response.status == 200
            altered = {**HEADERS, "X-Secret": "synthetic-rotated-secret"}
            async with session.post(url, data=encoded_callback(), headers=altered) as response:
                assert response.status == 401
        await asyncio.wait_for(paid_receipt(issuance), timeout=5)
        assert len(reads) == 1
    finally:
        await runtime.stop()


async def test_failed_listener_bind_closes_client_without_starting_a_worker(issuance, settings):
    listener = await asyncio.start_server(
        lambda reader, writer: writer.close(), host="127.0.0.1", port=0
    )
    port = listener.sockets[0].getsockname()[1]
    configuration = options(settings, port=port)
    created = []

    def client(*args, **kwargs):
        value = PlategaClient(*args, **kwargs)
        created.append(value)
        return value

    runtime = PaymentRuntime(
        configuration,
        issuance.orders.database,
        transport=httpx.MockTransport(lambda request: provider_response(issuance)),
    )
    try:
        with (
            patch("sui_bot.payments.runtime.lifecycle.PlategaClient", client),
            pytest.raises(OSError),
        ):
            await runtime.start()
    finally:
        listener.close()
        await listener.wait_closed()
    assert created[0]._http.is_closed
    assert runtime.worker is None
    assert runtime.server is None
    assert runtime.stack is None


async def test_duplicate_start_does_not_create_another_client_or_worker(issuance, settings):
    runtime = PaymentRuntime(
        PaymentRuntimeSettings(provider=settings),
        issuance.orders.database,
        transport=httpx.MockTransport(lambda request: provider_response(issuance)),
    )
    try:
        await runtime.start()
        original = runtime.client
        with pytest.raises(RuntimeError, match="already running"):
            await runtime.start()
        assert runtime.client is original
    finally:
        await runtime.stop()


async def test_cancelled_stop_waits_for_owned_cleanup_instead_of_orphaning_it(issuance, settings):
    runtime = PaymentRuntime(PaymentRuntimeSettings(provider=settings), issuance.orders.database)
    entered, finish, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def cleanup():
        entered.set()
        await finish.wait()
        closed.set()

    runtime.stack = AsyncExitStack()
    runtime.stack.push_async_callback(cleanup)
    task = asyncio.create_task(runtime.stop())
    await asyncio.wait_for(entered.wait(), timeout=1)
    task.cancel()
    finish.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set()
    assert runtime.stack is None
