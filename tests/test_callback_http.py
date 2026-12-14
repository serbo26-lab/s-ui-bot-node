"""Native HTTP acceptance is authenticated, bounded, redacted and committed before 200."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiosqlite
import pytest
from aiohttp.test_utils import make_mocked_request

from sui_bot.payments.runtime.settings import CallbackHTTPSettings
from tests.callback_fixtures import encoded_callback
from tests.payment_runtime_fixtures import HEADERS, event_count, post
from tests.payment_runtime_fixtures import callback_http as callback_http
from tests.test_orders import orders as orders
from tests.test_platega_client import MERCHANT, SECRET
from tests.test_platega_client import settings as settings


async def test_real_http_commits_before_success_and_duplicate_keeps_one_event(callback_http):
    raw = encoded_callback()
    first, second = await post(callback_http, raw), await post(callback_http, raw)
    assert first.status == 200
    assert second.status == 200
    assert await first.text() == ""
    assert await event_count(callback_http) == 1
    assert (await callback_http.inbox.pending())[0].requested_generation == 2
    assert len(callback_http.wakes) == 2
    assert callback_http.handler.inflight == 0


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Content-Type": "application/json"},
        {**HEADERS, "X-Secret": "wrong"},
        {**HEADERS, "X-MerchantId": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeea"},
        [
            ("X-MerchantId", MERCHANT),
            ("X-MerchantId", MERCHANT),
            ("X-Secret", SECRET),
            ("Content-Type", "application/json"),
        ],
        [
            ("X-MerchantId", MERCHANT),
            ("X-Secret", SECRET),
            ("X-Secret", SECRET),
            ("Content-Type", "application/json"),
        ],
    ],
)
async def test_missing_wrong_or_duplicate_auth_headers_cannot_write(callback_http, headers):
    response = await post(callback_http, b"not-json", headers=headers)
    assert response.status == 401
    assert await response.text() == ""
    assert await event_count(callback_http) == 0
    assert callback_http.wakes == []


async def test_unauthorized_request_is_rejected_without_touching_body_or_sql(callback_http):
    body = SimpleNamespace(iter_chunked=lambda size: pytest.fail("Unauthenticated body was read"))
    request = make_mocked_request("POST", callback_http.options.path, payload=body)
    response = await callback_http.handler(request)
    assert response.status == 401
    assert await event_count(callback_http) == 0


@pytest.mark.parametrize("name", ["X-MerchantId", "X-Secret"])
async def test_auth_header_duplicates_are_case_insensitive(callback_http, name):
    headers = list(HEADERS.items()) + [(name.lower(), HEADERS[name])]
    request = make_mocked_request("POST", callback_http.options.path, headers=headers)
    response = await callback_http.handler(request)
    assert response.status == 401
    assert await event_count(callback_http) == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"Content-Type": "text/plain"},
        {"Content-Encoding": "gzip"},
        {"Content-Encoding": "deflate"},
    ],
)
async def test_unsupported_content_type_or_encoding_is_rejected(callback_http, extra):
    response = await post(callback_http, encoded_callback(), headers={**HEADERS, **extra})
    assert response.status == 415
    assert await event_count(callback_http) == 0


@pytest.mark.parametrize("raw", [b"{", b"[]", b'{"id":"a","id":"b"}', b'{"amount":NaN}'])
async def test_malformed_or_ambiguous_json_has_a_redacted_client_error(callback_http, raw):
    response = await post(callback_http, raw)
    assert response.status == 400
    assert await response.text() == ""
    assert await event_count(callback_http) == 0


async def test_streaming_body_bound_is_enforced_without_content_length(callback_http):
    async def chunks():
        for _ in range(9):
            yield b"x" * 8192

    response = await post(callback_http, chunks())
    assert response.status == 413
    assert await event_count(callback_http) == 0
    assert callback_http.handler.inflight == 0


async def test_subscription_callback_is_durable_without_waking_a_payment_reader(callback_http):
    response = await post(callback_http, encoded_callback(status="SUBSCRIPTION_ACTIVATED"))
    assert response.status == 200
    assert await event_count(callback_http) == 1
    assert await callback_http.inbox.pending() == ()
    assert callback_http.wakes == []


async def test_final_sql_commit_failure_cannot_return_http_success(callback_http, monkeypatch):
    async def fail_commit(connection):
        raise aiosqlite.OperationalError(SECRET)

    with monkeypatch.context() as failed:
        failed.setattr(aiosqlite.Connection, "commit", fail_commit)
        response = await post(callback_http, encoded_callback())
    assert response.status == 503
    assert await response.text() == ""
    assert await event_count(callback_http) == 0
    assert callback_http.wakes == []
    assert (await post(callback_http, encoded_callback())).status == 200


async def test_native_sqlite_contention_uses_the_short_intake_budget(callback_http, orders):
    async with orders.database.transaction():
        response = await asyncio.wait_for(post(callback_http, encoded_callback()), timeout=2)
    assert response.status == 503
    assert await event_count(callback_http) == 0
    assert (await post(callback_http, encoded_callback())).status == 200


async def test_failed_wake_hint_does_not_turn_durable_acceptance_into_failure(
    callback_http, caplog
):
    def failed_hint(transaction_id):
        raise RuntimeError(SECRET)

    callback_http.handler.wake = failed_hint
    response = await post(callback_http, encoded_callback())
    assert response.status == 200
    assert await event_count(callback_http) == 1
    assert len(await callback_http.inbox.pending()) == 1
    assert SECRET not in caplog.text


async def test_unexpected_error_is_redacted_and_releases_capacity(
    callback_http, monkeypatch, caplog
):
    failed = AsyncMock(side_effect=RuntimeError(SECRET))
    monkeypatch.setattr(callback_http.inbox, "receive", failed)
    response = await post(callback_http, encoded_callback())
    assert response.status == 500
    assert await response.text() == ""
    assert callback_http.handler.inflight == 0
    assert SECRET not in caplog.text


async def test_timeout_and_cancelled_intake_do_not_leak_inflight_capacity(
    callback_http, monkeypatch
):
    callback_http.handler.settings = CallbackHTTPSettings(
        request_timeout_seconds=0.1, busy_timeout_ms=1, max_inflight=1
    )

    async def waiting(*args, **kwargs):
        await asyncio.Future()

    monkeypatch.setattr(callback_http.inbox, "receive", waiting)
    response = await post(callback_http, encoded_callback())
    assert response.status == 503
    assert callback_http.handler.inflight == 0
    assert await event_count(callback_http) == 0


async def test_overlapping_authorized_requests_are_bounded(callback_http, monkeypatch):
    entered, finish = asyncio.Event(), asyncio.Event()
    original = callback_http.inbox.receive

    async def waiting(*args, **kwargs):
        entered.set()
        await finish.wait()
        return await original(*args, **kwargs)

    monkeypatch.setattr(callback_http.inbox, "receive", waiting)
    first = asyncio.create_task(post(callback_http, encoded_callback()))
    await asyncio.wait_for(entered.wait(), timeout=1)
    try:
        second = await post(callback_http, encoded_callback())
        assert second.status == 503
    finally:
        finish.set()
        accepted = await first
    assert accepted.status == 200
    assert callback_http.handler.inflight == 0


async def test_unknown_paths_and_methods_do_not_expose_a_diagnostic_route(callback_http):
    get = await callback_http.client.get(callback_http.options.path)
    absent = await callback_http.client.post(
        "/not-a-hook", data=encoded_callback(), headers=HEADERS
    )
    assert get.status == 405
    assert absent.status == 404
    assert await event_count(callback_http) == 0
