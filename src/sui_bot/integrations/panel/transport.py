"""Shared bounded HTTPS transport; wire contracts are decoded by each adapter."""

import asyncio
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import SecretStr

from sui_bot.integrations.http import ResponseTooLarge, response_bytes
from sui_bot.integrations.panel.errors import PanelError


class ConnectionSettings(Protocol):
    api_url: str
    timeout_seconds: float

    def token(self) -> SecretStr: ...


@dataclass(frozen=True)
class PanelReply:
    status: int
    content: bytearray = field(repr=False)


class PanelTransport:
    def __init__(
        self,
        settings: ConnectionSettings,
        *,
        limit: int,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.timeout, self.limit = settings.timeout_seconds, limit
        self._http = httpx.AsyncClient(
            base_url=settings.api_url,
            headers={"Token": settings.token().get_secret_value(), "Accept": "application/json"},
            timeout=httpx.Timeout(self.timeout, connect=min(5, self.timeout)),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def exchange(
        self,
        method: str,
        path: str,
        params: dict[str, str | int],
        *,
        content: bytes | None = None,
        form: dict[str, str] | None = None,
    ) -> PanelReply:
        if content is not None and form is not None:
            raise ValueError("A panel request has one body encoding")
        try:
            async with (
                asyncio.timeout(self.timeout),
                self._http.stream(
                    method,
                    path,
                    params=params,
                    content=content,
                    data=form,
                    headers={"Content-Type": "application/json"} if content is not None else None,
                ) as response,
            ):
                body = await response_bytes(response, limit=self.limit)
                return PanelReply(response.status_code, body)
        except ResponseTooLarge as error:
            raise PanelError("response_too_large", status=error.status) from None
        except httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout:
            raise PanelError("connection_unavailable", retryable=True) from None
        except TimeoutError, httpx.TransportError:
            raise PanelError("transport_error", retryable=True) from None
