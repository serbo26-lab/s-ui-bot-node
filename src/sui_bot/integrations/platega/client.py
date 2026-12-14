"""One bounded authenticated GET; failures never become proof of non-payment."""

import asyncio
import hmac
from types import TracebackType
from uuid import UUID

import httpx

from sui_bot.integrations.http import ResponseTooLarge, response_bytes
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
    merchant_ok = hmac.compare_digest(
        merchant_header.encode(), str(credentials.merchant_id).encode()
    )
    secret_ok = hmac.compare_digest(
        secret_header.encode(), credentials.secret.get_secret_value().encode()
    )
    return merchant_ok & secret_ok


class PlategaClient:
    def __init__(
        self, settings: PlategaSettings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        credentials = settings.credentials()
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
        try:
            async with (
                asyncio.timeout(self.settings.timeout_seconds),
                self._http.stream("GET", f"transaction/{requested}") as response,
            ):
                content = await response_bytes(response, limit=MAX_RESPONSE_BYTES)
                if response.status_code != 200:
                    raise PlategaError("unexpected_response", status=response.status_code)
                result = decode_transaction(content)
                if result.id != requested:
                    raise PlategaError("transaction_mismatch")
                if result.merchant_id != self._merchant_id:
                    raise PlategaError("merchant_mismatch")
                return result
        except ResponseTooLarge as error:
            raise PlategaError("response_too_large", status=error.status) from None
        except TimeoutError, httpx.TransportError:
            raise PlategaError("transport_error") from None
