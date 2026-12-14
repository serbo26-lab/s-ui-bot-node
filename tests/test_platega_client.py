"""No credentials or real payments are required to exercise the provider boundary."""

import asyncio
import traceback

import httpx
import pytest
from pydantic import ValidationError

from sui_bot.integrations.platega.client import PlategaClient, authenticate_callback
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.settings import PlategaSettings
from sui_bot.integrations.platega.wire import MAX_RESPONSE_BYTES

TRANSACTION = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee1"
MERCHANT = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeee2"
SECRET = "synthetic-provider-secret"
API = "https://payments.example.test/"


@pytest.fixture
def settings(tmp_path):
    merchant, secret = tmp_path / "merchant", tmp_path / "secret"
    merchant.write_text(MERCHANT + "\n")
    secret.write_text(SECRET + "\n")
    return PlategaSettings(api_url=API, merchant_id_file=merchant, secret_file=secret)


@pytest.fixture
def wire():
    return {
        "id": TRANSACTION,
        "mechantId": MERCHANT,
        "payload": "order:synthetic-one",
        "status": "CONFIRMED",
        "paymentDetails": {"amount": 100, "currency": "RUB"},
    }


async def test_single_authenticated_get_returns_only_typed_evidence(settings, wire):
    calls = []

    def handle(request):
        calls.append(request)
        assert request.method == "GET"
        assert request.url == API + "transaction/" + TRANSACTION
        assert request.headers["X-MerchantId"] == MERCHANT
        assert request.headers["X-Secret"] == SECRET
        assert not request.url.query
        return httpx.Response(200, json=wire)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        value = await client.transaction(TRANSACTION)
    assert value.status == "CONFIRMED"
    assert len(calls) == 1


@pytest.mark.parametrize("status", [301, 302, 307, 400, 401, 403, 404, 408, 429, 500, 503])
async def test_http_failure_or_redirect_is_not_terminal_payment_evidence(settings, status):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(status, content=SECRET, headers={"Location": API + "other"})

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="unexpected_response") as caught:
            await client.transaction(TRANSACTION)
    assert caught.value.status == status
    assert SECRET not in "".join(traceback.format_exception(caught.value))
    assert len(calls) == 1


async def test_unknown_status_remains_an_observation_not_a_failed_payment(settings, wire):
    wire["status"] = "UNKNOWN"
    async with PlategaClient(
        settings, transport=httpx.MockTransport(lambda request: httpx.Response(200, json=wire))
    ) as client:
        observed = await client.transaction(TRANSACTION)
    assert observed.status == "UNKNOWN"


async def test_wrong_transaction_body_is_rejected(settings, wire):
    wire["id"] = MERCHANT
    async with PlategaClient(
        settings, transport=httpx.MockTransport(lambda request: httpx.Response(200, json=wire))
    ) as client:
        with pytest.raises(PlategaError, match="transaction_mismatch"):
            await client.transaction(TRANSACTION)


async def test_cross_merchant_response_is_not_exposed(settings, wire):
    wire["mechantId"] = TRANSACTION
    async with PlategaClient(
        settings, transport=httpx.MockTransport(lambda request: httpx.Response(200, json=wire))
    ) as client:
        with pytest.raises(PlategaError, match="merchant_mismatch"):
            await client.transaction(TRANSACTION)


@pytest.mark.parametrize(
    "failure", [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
)
async def test_transport_failure_is_redacted_and_not_retried(settings, failure):
    calls = []

    def handle(request):
        calls.append(request)
        raise failure(SECRET, request=request)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="transport_error") as caught:
            await client.transaction(TRANSACTION)
    assert SECRET not in "".join(traceback.format_exception(caught.value))
    assert len(calls) == 1


async def test_total_deadline_covers_slow_transport(settings):
    settings = settings.model_copy(update={"timeout_seconds": 0.02})

    async def handle(request):
        await asyncio.sleep(10)
        return httpx.Response(200)

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="transport_error"):
            await client.transaction(TRANSACTION)


async def test_cancellation_propagates_instead_of_becoming_payment_failure(settings):
    async def handle(request):
        raise asyncio.CancelledError

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.transaction(TRANSACTION)


async def test_response_budget_is_enforced_on_streamed_content(settings):
    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            for _ in range(5):
                yield b"x" * 16_384

    def handle(request):
        return httpx.Response(200, stream=Chunks())

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(PlategaError, match="response_too_large"):
            await client.transaction(TRANSACTION)
    assert MAX_RESPONSE_BYTES == 64 * 1024


async def test_invalid_identifier_never_reaches_transport(settings):
    def handle(request):
        pytest.fail("Invalid transaction must not reach transport")

    async with PlategaClient(settings, transport=httpx.MockTransport(handle)) as client:
        with pytest.raises(ValueError):
            await client.transaction("../other")


async def test_broken_success_body_is_redacted(settings):
    async with PlategaClient(
        settings, transport=httpx.MockTransport(lambda request: httpx.Response(200, content=SECRET))
    ) as client:
        with pytest.raises(PlategaError, match="protocol_error") as caught:
            await client.transaction(TRANSACTION)
    assert SECRET not in "".join(traceback.format_exception(caught.value))


@pytest.mark.parametrize(
    "url",
    [
        "http://payments.example.test/",
        API + "path/",
        API + "?secret=x",
        API + "#x",
        "https://user:password@payments.example.test/",
        "https://[broken",
        "invalid",
    ],
)
def test_only_clean_https_roots_are_accepted(settings, url):
    data = settings.model_dump() | {"api_url": url}
    with pytest.raises(ValidationError):
        PlategaSettings.model_validate(data)


@pytest.mark.parametrize("secret", ["", "hello world", "line\nbreak", "x" * 1025])
def test_invalid_credentials_fail_before_a_client_is_created(settings, secret):
    settings.secret_file.write_text(secret)
    with pytest.raises(ValueError, match="secret file"):
        PlategaClient(settings)


def test_credential_representation_is_safe(settings):
    credentials = settings.credentials()
    assert SECRET not in repr(credentials)
    assert MERCHANT not in repr(credentials)


@pytest.mark.parametrize(
    "merchant,secret,valid",
    [
        (MERCHANT, SECRET, True),
        (MERCHANT.upper(), SECRET, True),
        (MERCHANT, SECRET.upper(), False),
        (MERCHANT, "wrong", False),
        ("other", SECRET, False),
        ("", "", False),
        ("x" * 1025, SECRET, False),
        (MERCHANT, "x" * 1025, False),
        (MERCHANT, "\u2603", False),
        (MERCHANT, "\ud800", False),
    ],
)
def test_callbacks_require_same_merchant_and_exact_secret(settings, merchant, secret, valid):
    assert authenticate_callback(settings.credentials(), merchant, secret) is valid


async def test_tls_verification_and_environment_isolation(settings, wire, monkeypatch):
    original = httpx.AsyncClient
    options = {}

    def factory(**kwargs):
        options.update(kwargs)
        return original(**kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    async with PlategaClient(
        settings, transport=httpx.MockTransport(lambda request: httpx.Response(200, json=wire))
    ) as client:
        await client.transaction(TRANSACTION)
    assert options["verify"] is True
    assert options["trust_env"] is False
    assert options["follow_redirects"] is False
