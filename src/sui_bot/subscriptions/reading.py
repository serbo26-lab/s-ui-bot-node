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


async def observe_clients(panel: NativeSubscriptions) -> tuple[NativeClientSummary, ...]:
    values = tuple(NativeClientSummary.model_validate(value) for value in await panel.clients())
    if len({value.id for value in values}) != len(values):
        raise PanelError("client_identity_conflict")
    return values


def recognize_paid(
    clients: tuple[NativeClientSummary, ...], plans: Mapping[str, str]
) -> tuple[PaidAccess[NativeClientSummary], ...]:
    """Use an already validated observation without another panel read."""
    return tuple(
        PaidAccess(client, markers)
        for client in clients
        if (markers := paid_markers(client.desc, plans)) is not None
    )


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
        return recognize_paid(await observe_clients(self.panel), self.plans)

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
