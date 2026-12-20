"""Shared bounded HTTPS transport; wire contracts are decoded by each adapter."""

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import SecretStr

from sui_bot.integrations.http import ResponseTooLarge, response_bytes
from sui_bot.integrations.panel.errors import PanelError

LOGGER = logging.getLogger(__name__)
TRANSPORT_EVENTS: dict[type[Exception], str] = {
    httpx.ConnectError: "panel_connect_error",
    httpx.ConnectTimeout: "panel_connect_timeout",
    httpx.PoolTimeout: "panel_pool_timeout",
    httpx.ReadTimeout: "panel_read_timeout",
    httpx.WriteTimeout: "panel_write_timeout",
    TimeoutError: "panel_deadline",
}
OTHER_TRANSPORT_EVENT = "panel_transport_error"
DEADLINES = {
    "connection.connect_tcp": "panel_deadline_connect",
    "connection.start_tls": "panel_deadline_connect",
    "http11.send_request_headers": "panel_deadline_write",
    "http11.send_request_body": "panel_deadline_write",
    "http11.receive_response_headers": "panel_deadline_read",
    "http11.receive_response_body": "panel_deadline_read",
}
PANEL_EVENTS = frozenset(
    [
        *TRANSPORT_EVENTS.values(),
        OTHER_TRANSPORT_EVENT,
        *DEADLINES.values(),
        "panel_deadline_before_io",
    ]
)


def _failure(error: Exception, phase: str) -> PanelError:
    event = next(
        (name for kind, name in TRANSPORT_EVENTS.items() if isinstance(error, kind)),
        OTHER_TRANSPORT_EVENT,
    )
    if isinstance(error, TimeoutError):
        event = phase
    LOGGER.warning(event, extra={"service_code": event})
    # The native writer relies on this distinction for uncertain commits.
    before_send = isinstance(error, httpx.ConnectError | httpx.ConnectTimeout | httpx.PoolTimeout)
    return PanelError(
        "connection_unavailable" if before_send else "transport_error", retryable=True
    )


class _RequestTrace:
    """HTTP Core awaits a coroutine for each event, including cleanup after timeout."""

    def __init__(self, native: bool) -> None:
        self.phase = "panel_deadline_before_io" if native else "panel_deadline"

    async def __call__(self, event: str, _info: object) -> None:
        # Keep only the last recognized phase. A cancellation also emits close
        # events, which must not overwrite the stage where the deadline elapsed.
        if event.endswith(".started"):
            self.phase = DEADLINES.get(event.removesuffix(".started"), self.phase)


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
        self._native = transport is None or isinstance(transport, httpx.AsyncHTTPTransport)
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
        trace = _RequestTrace(self._native)
        try:
            async with (
                asyncio.timeout(self.timeout),
                self._http.stream(
                    method,
                    path,
                    params=params,
                    content=content,
                    data=form,
                    extensions={"trace": trace},
                    headers={"Content-Type": "application/json"} if content is not None else None,
                ) as response,
            ):
                body = await response_bytes(response, limit=self.limit)
                return PanelReply(response.status_code, body)
        except ResponseTooLarge as error:
            raise PanelError("response_too_large", status=error.status) from None
        except (TimeoutError, httpx.TransportError) as error:
            raise _failure(error, trace.phase) from None
