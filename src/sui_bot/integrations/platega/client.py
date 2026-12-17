"""Bounded authenticated provider transport without implicit retries or redirects."""

import asyncio
import hmac
from types import TracebackType
from typing import Literal
from uuid import UUID

import httpx
from pydantic import ValidationError

from sui_bot.integrations.http import ResponseTooLarge, response_bytes
from sui_bot.integrations.platega.creation import CreatedInvoice, CreateRequest, decode_invoice
from sui_bot.integrations.platega.errors import PlategaError
from sui_bot.integrations.platega.models import Transaction, identifier
from sui_bot.integrations.platega.settings import Credentials, PlategaSettings
from sui_bot.integrations.platega.wire import MAX_RESPONSE_BYTES, decode_transaction


def authenticate_callback(
    credentials: Credentials, merchant_header: str, secret_header: str
) -> bool:
    if (
        len(merchant_header) > 1024
        or len(secret_header) > 1024
        or not merchant_header.isascii()
        or not secret_header.isascii()
    ):
        return False
    try:
        merchant = identifier(merchant_header)
    except ValueError:
        merchant_ok = False
    else:
        merchant_ok = hmac.compare_digest(merchant.bytes, credentials.merchant_id.bytes)
    secret_ok = hmac.compare_digest(
        secret_header.encode(), credentials.secret.get_secret_value().encode()
    )
    return merchant_ok & secret_ok


class PlategaClient:
    def __init__(
        self,
        settings: PlategaSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        credentials: Credentials | None = None,
    ) -> None:
        self.settings = settings
        credentials = (
            Credentials.model_validate(credentials)
            if credentials is not None
            else settings.credentials()
        )
        self._merchant_id = credentials.merchant_id
        self._http = httpx.AsyncClient(
            base_url=settings.api_url,
            headers={
                "X-MerchantId": str(credentials.merchant_id),
                "X-Secret": credentials.secret.get_secret_value(),
                "Accept": "application/json",
            },
            timeout=httpx.Timeout(
                settings.timeout_seconds, connect=min(5, settings.timeout_seconds)
            ),
            limits=httpx.Limits(max_connections=2, max_keepalive_connections=1),
            verify=True,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    @property
    def merchant_id(self) -> UUID:
        return self._merchant_id

    async def __aenter__(self) -> PlategaClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def transaction(self, transaction_id: UUID | str) -> Transaction:
        requested = identifier(transaction_id)
        result = decode_transaction(await self._request("GET", f"transaction/{requested}"))
        if result.id != requested:
            raise PlategaError("transaction_mismatch")
        if result.merchant_id != self._merchant_id:
            raise PlategaError("merchant_mismatch")
        return result

    async def create(self, request: CreateRequest, *, content: bytes) -> CreatedInvoice:
        try:
            value = CreateRequest.model_validate(request)
        except ValidationError:
            raise PlategaError("request_invalid") from None
        if value.merchant_id != self._merchant_id:
            raise PlategaError("merchant_mismatch")
        if not isinstance(content, bytes) or content != value.content():
            raise PlategaError("request_mismatch")
        result = await self._request("POST", "v2/transaction/process", content=content)
        return decode_invoice(result, expected_merchant=self._merchant_id)

    async def _request(
        self, method: Literal["GET", "POST"], path: str, *, content: bytes | None = None
    ) -> bytearray:
        try:
            async with (
                asyncio.timeout(self.settings.timeout_seconds),
                self._http.stream(
                    method,
                    path,
                    content=content,
                    headers={"Content-Type": "application/json"} if content is not None else {},
                ) as response,
            ):
                body = await response_bytes(response, limit=MAX_RESPONSE_BYTES)
                success = response.status_code == 200 if method == "GET" else response.is_success
                if not success:
                    raise PlategaError("unexpected_response", status=response.status_code)
                return body
        except ResponseTooLarge as error:
            raise PlategaError("response_too_large", status=error.status) from None
        except TimeoutError, httpx.TransportError:
            raise PlategaError("transport_error") from None
