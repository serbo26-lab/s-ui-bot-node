"""Authenticated POST uses frozen money and one request, never transport retries."""

import asyncio
import json
import traceback
from decimal import Decimal

import httpx
import pytest

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.wire import MAX_RESPONSE_BYTES
from tests.test_platega_client import API, MERCHANT, SECRET, TRANSACTION
from tests.test_platega_client import settings as settings
from tests.test_platega_creation import CHECKOUT
from tests.test_platega_creation import request_value as request_value
from tests.test_platega_creation import response_value as response_value


@pytest.mark.parametrize("status", [200, 201, 202])
async def test_single_post_uses_configured_account_and_exact_frozen_json(
    settings, request_value, response_value, status
):
    calls = []
    content = request_value.content()

    def handle(request):
        calls.append(request)
        assert request.method == "POST"
        assert request.url == API + "v2/transaction/process"
        assert request.headers["X-MerchantId"] == MERCHANT
        assert request.headers["X-Secret"] == SECRET
        assert request.headers["Content-Type"] == "application/json"
        assert "Idempotency-Key" not in request.headers
        assert request.content == content
        decoded = json.loads(request.content, parse_float=Decimal)
        assert decoded["paymentDetails"] == {"amount": Decimal("100.01"), "currency": "RUB"}
        assert "id" not in decoded
        assert "paymentMethod" not in decoded
        return httpx.Response(status, json=response_value)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        invoice = await client.create(request_value, content=content)
    assert str(invoice.transaction_id) == TRANSACTION
    assert invoice.checkout_url.get_secret_value() == CHECKOUT
    assert len(calls) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 400, 401, 403, 404, 408, 429, 500, 503])
async def test_failed_or_redirected_post_is_not_retried(settings, request_value, status):
    calls = []
    content = request_value.content()

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=SECRET, headers={"Location": API + "other"})

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="unexpected_response") as caught:
            await client.create(request_value, content=content)
    assert caught.value.status == status
    assert SECRET not in "".join(traceback.format_exception(caught.value))
    assert len(calls) == 1


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
)
async def test_transport_failure_has_no_automatic_second_post(settings, request_value, failure):
    calls = []
    content = request_value.content()

    def handle(request):
        calls.append(request)
        raise failure(SECRET, request=request)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="transport_error") as caught:
            await client.create(request_value, content=content)
    assert SECRET not in "".join(traceback.format_exception(caught.value))
    assert len(calls) == 1


async def test_post_total_deadline_covers_slow_transport(settings, request_value):
    settings = settings.model_copy(update={"timeout_seconds": 0.02})
    calls = []
    content = request_value.content()

    async def handle(request):
        calls.append(request)
        await asyncio.sleep(10)
        return httpx.Response(200)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="transport_error"):
            await client.create(request_value, content=content)
    assert len(calls) == 1


async def test_cancellation_is_propagated_without_a_second_post(settings, request_value):
    calls = []
    content = request_value.content()

    async def handle(request):
        calls.append(request)
        raise asyncio.CancelledError

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.create(request_value, content=content)
    assert len(calls) == 1


@pytest.mark.parametrize("kind", ["different", "whitespace", "mutable", "text"])
async def test_request_body_mismatch_never_reaches_transport(settings, request_value, kind):
    original = request_value.content()
    content = {
        "different": b"{}",
        "whitespace": original + b"\n",
        "mutable": bytearray(original),
        "text": original.decode(),
    }[kind]

    def handle(request):
        pytest.fail("Mismatched or mutable content must not reach transport")

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="request_mismatch"):
            await client.create(request_value, content=content)


async def test_invalid_model_copy_cannot_start_a_post(settings, request_value):
    content = request_value.content()
    invalid = request_value.model_copy(update={"amount_minor": True})

    def handle(request):
        pytest.fail("Invalid money must not reach transport")

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="request_invalid"):
            await client.create(invalid, content=content)


async def test_wrong_request_account_cannot_start_a_post(settings, request_value):
    another = request_value.model_copy(update={"merchant_id": TRANSACTION})
    content = another.content()

    def handle(request):
        pytest.fail("A different account must not reach transport")

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="merchant_mismatch"):
            await client.create(another, content=content)


@pytest.mark.parametrize(
    "fields",
    [
        {"merchantId": MERCHANT},
        {"merchantId": MERCHANT.upper()},
        {"mechantId": MERCHANT},
        {"merchantId": MERCHANT.upper(), "mechantId": MERCHANT},
        {"merchantId": None},
    ],
)
async def test_optional_response_account_claims_are_checked_when_available(
    settings, request_value, response_value, fields
):
    response_value.update(fields)
    content = request_value.content()
    async with PlategaClient(
        settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response_value)),
    ) as client:
        invoice = await client.create(request_value, content=content)
    assert str(invoice.transaction_id) == TRANSACTION


@pytest.mark.parametrize(
    "fields,code",
    [
        ({"merchantId": TRANSACTION}, "merchant_mismatch"),
        ({"merchantId": "not-a-uuid"}, "protocol_error"),
        ({"merchantId": MERCHANT, "mechantId": TRANSACTION}, "protocol_error"),
    ],
)
async def test_wrong_or_ambiguous_response_account_cannot_be_issued(
    settings, request_value, response_value, fields, code
):
    response_value.update(fields)
    content = request_value.content()
    async with PlategaClient(
        settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response_value)),
    ) as client:
        with pytest.raises(PlategaError, match=code):
            await client.create(request_value, content=content)


@pytest.mark.parametrize(
    "reply,code",
    [
        (b"not json", "protocol_error"),
        (b"{}", "protocol_error"),
        (b"x" * (MAX_RESPONSE_BYTES + 1), "response_too_large"),
    ],
)
async def test_malformed_success_never_triggers_a_replacement_post(
    settings, request_value, reply, code
):
    calls = []
    content = request_value.content()

    def handle(request):
        calls.append(request)
        return httpx.Response(200, content=reply)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match=code):
            await client.create(request_value, content=content)
    assert len(calls) == 1
