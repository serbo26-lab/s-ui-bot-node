"""Read existing S-UI clients/groups through native routes; no mutation methods."""

from types import TracebackType

import httpx
from pydantic import TypeAdapter, ValidationError

from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.codec import envelope
from sui_bot.integrations.panel.native.models import ClientID, NativeClient, NativeClientSummary
from sui_bot.integrations.panel.native.settings import NativePanelSettings
from sui_bot.integrations.panel.transport import PanelTransport

MAX_RESPONSE_BYTES = 4 * 1024 * 1024
IDENTIFIER = TypeAdapter(ClientID)
SUMMARIES = TypeAdapter(list[NativeClientSummary])
CLIENTS = TypeAdapter(list[NativeClient])
GROUPS = TypeAdapter(list[str])


def client_rows(value: object) -> object:
    if not isinstance(value, dict) or "clients" not in value:
        raise PanelError("protocol_error", status=200)
    return value["clients"]


class NativePanelClient:
    def __init__(
        self,
        settings: NativePanelSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        settings = NativePanelSettings.model_validate(settings)
        self._connection = PanelTransport(settings, limit=MAX_RESPONSE_BYTES, transport=transport)

    async def __aenter__(self) -> NativePanelClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._connection.aclose()

    async def _get(self, path: str, params: dict[str, str | int]) -> object:
        reply = await self._connection.exchange("GET", path, params)
        if reply.status != 200:
            raise PanelError(
                "unexpected_response",
                status=reply.status,
                retryable=reply.status in {408, 425, 429} or reply.status >= 500,
            )
        return envelope(reply.content)

    async def clients(self) -> tuple[NativeClientSummary, ...]:
        try:
            values = SUMMARIES.validate_python(client_rows(await self._get("clients", {})))
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if len({value.id for value in values}) != len(values):
            raise PanelError("client_identity_conflict", status=200)
        return tuple(values)

    async def client(self, client_id: int) -> NativeClient:
        identifier = IDENTIFIER.validate_python(client_id)
        try:
            values = CLIENTS.validate_python(
                client_rows(await self._get("clients", {"id": identifier}))
            )
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if not values:
            raise PanelError("client_unavailable", status=200)
        if len(values) != 1 or values[0].id != identifier:
            raise PanelError("client_identity_conflict", status=200)
        return values[0]

    async def group_names(self) -> tuple[str, ...]:
        try:
            values = GROUPS.validate_python(await self._get("antiabuse/groups", {}), strict=True)
        except ValidationError:
            raise PanelError("protocol_error", status=200) from None
        if any(not value for value in values) or len(set(values)) != len(values):
            raise PanelError("protocol_error", status=200)
        return tuple(values)
