"""Current-owner paid reads use native markers, not another subscription registry."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Protocol

from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.subscriptions.markers import PaidMarkers, paid_markers


class NativeSubscriptions(Protocol):
    async def clients(self) -> tuple[NativeClientSummary, ...]: ...

    async def client(self, client_id: int) -> NativeClient: ...


class SubscriptionUnavailable(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The subscription is unavailable for this customer")


@dataclass(frozen=True)
class PaidAccess[Projection: NativeClientSummary]:
    client: Projection = field(repr=False)
    markers: PaidMarkers = field(repr=False)


class PaidSubscriptions:
    def __init__(self, panel: NativeSubscriptions, plans: Mapping[str, str]) -> None:
        self.panel = panel
        self.plans: Mapping[str, str] = MappingProxyType(dict(plans))

    async def list(self, telegram_id: int) -> tuple[PaidAccess[NativeClientSummary], ...]:
        positive(telegram_id)
        return tuple(
            access for access in await self.list_all() if access.markers.telegram_id == telegram_id
        )

    async def list_all(self) -> tuple[PaidAccess[NativeClientSummary], ...]:
        """Share native validation and marker recognition with administrative observations."""
        clients = await self.panel.clients()
        result = []
        seen: set[int] = set()
        for raw in clients:
            client = NativeClientSummary.model_validate(raw)
            if client.id in seen:
                raise PanelError("client_identity_conflict")
            seen.add(client.id)
            markers = paid_markers(client.desc, self.plans)
            if markers is not None:
                result.append(PaidAccess(client, markers))
        return tuple(result)

    async def get(self, telegram_id: int, client_id: int) -> PaidAccess[NativeClient]:
        positive(telegram_id)
        positive(client_id)
        # A saved Telegram card or an earlier list is never current owner proof.
        client = NativeClient.model_validate(await self.panel.client(client_id))
        if client.id != client_id:
            raise PanelError("client_identity_conflict")
        markers = paid_markers(client.desc, self.plans)
        if markers is None or markers.telegram_id != telegram_id:
            raise SubscriptionUnavailable()
        return PaidAccess(client, markers)
