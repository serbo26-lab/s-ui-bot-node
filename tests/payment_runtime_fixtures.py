"""Local TCP HTTP with native SQL and invented credentials only."""

from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.runtime.http import CallbackHandler, CallbackServer
from sui_bot.payments.runtime.settings import CallbackHTTPSettings
from sui_bot.storage.database import Database
from tests.test_catalog_drafts import NOW
from tests.test_orders import orders as orders
from tests.test_platega_client import MERCHANT, SECRET
from tests.test_platega_client import settings as settings

HEADERS = {"X-MerchantId": MERCHANT, "X-Secret": SECRET, "Content-Type": "application/json"}


@pytest.fixture
async def callback_http(orders, settings):
    options = CallbackHTTPSettings(request_timeout_seconds=20, busy_timeout_ms=50, max_inflight=1)
    database = Database(orders.database.path, busy_timeout_ms=options.busy_timeout_ms)
    inbox = CallbackInbox(database, settings.credentials())
    wakes = []
    handler = CallbackHandler(inbox, options, wakes.append, clock=lambda: NOW)
    server = CallbackServer(handler, options)
    async with TestClient(TestServer(server.application(), auto_decompress=False)) as client:
        yield SimpleNamespace(
            client=client,
            inbox=inbox,
            handler=handler,
            options=options,
            wakes=wakes,
            database=database,
        )


async def post(context, data, *, headers=None):
    response = await context.client.post(
        context.options.path, data=data, headers=HEADERS if headers is None else headers
    )
    await response.read()
    return response


async def event_count(context):
    async with (
        context.database.connect() as connection,
        connection.execute("SELECT COUNT(*) FROM platega_callback_events") as cursor,
    ):
        return (await cursor.fetchone())[0]
