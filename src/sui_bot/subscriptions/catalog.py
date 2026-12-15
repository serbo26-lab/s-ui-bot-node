"""Read current paid access against SQL catalog markers without a per-client registry."""

from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from sui_bot.catalog.markers.models import Plan
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.models import NativeClient
from sui_bot.integrations.panel.native.subscriptions import SubscriptionURLs
from sui_bot.subscriptions.reading import NativeSubscriptions, PaidAccess, PaidSubscriptions


class PlanReader(Protocol):
    async def read(self) -> tuple[Plan, ...]: ...


class URLReader(Protocol):
    async def subscription_base(self) -> str: ...


class CatalogChanged(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The commercial marker catalog changed during the native read")


@dataclass(frozen=True)
class SubscriptionCard:
    access: PaidAccess[NativeClient] = field(repr=False)
    offer_title: str
    position: int
    total: int
    previous_id: int | None = field(repr=False)
    next_id: int | None = field(repr=False)
    observed_at: datetime
    urls: SubscriptionURLs | None = field(default=None, repr=False)


class CustomerSubscriptions:
    def __init__(
        self, panel: NativeSubscriptions, plans: PlanReader, urls: URLReader | None = None
    ) -> None:
        self.panel, self.plans, self.urls = panel, plans, urls

    async def read(self, actor_id: int, client_id: int | None = None) -> SubscriptionCard | None:
        positive(actor_id)
        if client_id is not None:
            positive(client_id)
        plans = await self.plans.read()
        service = PaidSubscriptions(self.panel, {value.marker: value.offer_key for value in plans})
        listed = sorted(await service.list(actor_id), key=lambda item: item.client.id)
        # Recheck the exact card after listing; an old view/list is not current
        # owner proof. A stale requested ID never selects another subscription.
        identifier = client_id
        if identifier is None and listed:
            identifier = listed[0].client.id
        base = None
        if self.urls is not None and any(item.client.id == identifier for item in listed):
            # Missing URL context must not hide otherwise readable access.
            # No old URL or native copy control is retained as a fallback.
            with suppress(PanelError):
                base = await self.urls.subscription_base()
        selected = await service.get(actor_id, identifier) if identifier is not None else None
        if await self.plans.read() != plans:
            raise CatalogChanged()
        if selected is None:
            return None
        identifiers = [value.client.id for value in listed]
        # A concurrent list/detail disagreement is unavailable, not an empty list
        # or a guessed successor. Refresh can request a new current observation.
        if selected.client.id not in identifiers:
            raise CatalogChanged()
        index = identifiers.index(selected.client.id)
        title = next(
            value.title for value in plans if value.offer_key == selected.markers.offer_key
        )
        urls = None
        if base is not None:
            with suppress(PanelError):
                urls = SubscriptionURLs.from_native(base, selected.client.name)
        return SubscriptionCard(
            selected,
            title,
            index + 1,
            len(listed),
            identifiers[index - 1] if index else None,
            identifiers[index + 1] if index + 1 < len(listed) else None,
            datetime.now(UTC),
            urls,
        )
