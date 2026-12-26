"""Read current paid access against SQL catalog markers without a per-client registry."""

from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from sui_bot.catalog.markers.models import Plan
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.client_ip import ClientIP
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.integrations.panel.native.subscriptions import (
    DEFAULT_VISIBLE,
    ShadowrocketLinks,
    SubscriptionContext,
    SubscriptionURLs,
)
from sui_bot.subscriptions.reading import NativeSubscriptions, PaidAccess, PaidSubscriptions


class PlanReader(Protocol):
    async def read(self) -> tuple[Plan, ...]: ...


class URLReader(Protocol):
    async def subscription_context(self) -> SubscriptionContext: ...

    async def shadowrocket_links(self, client_id: int, name: str) -> ShadowrocketLinks | None: ...


class CatalogChanged(RuntimeError):
    def __init__(self) -> None:
        super().__init__("The commercial marker catalog changed during the native read")


@dataclass(frozen=True)
class TrialDetails:
    client: NativeClient = field(repr=False)
    offer_title: str


class TrialReader(Protocol):
    async def list(self, telegram_id: int) -> tuple[NativeClientSummary, ...]: ...

    async def get(self, telegram_id: int, client_id: int) -> TrialDetails: ...


class IPReader(Protocol):
    async def client_ip(self, client_id: int) -> ClientIP | None: ...


def ip_identity(client: NativeClientSummary) -> tuple[int, str, str, str]:
    return client.created_at, client.name, client.desc, client.group


def matching_ip(
    before: NativeClientSummary | None, after: NativeClient, observation: ClientIP | None
) -> ClientIP | None:
    if (
        observation is None
        or before is None
        or before.id != after.id
        or ip_identity(before) != ip_identity(after)
        or (
            observation.client_created_at is not None
            and observation.client_created_at != after.created_at
        )
    ):
        return None
    return observation


def offer_title(plans: tuple[Plan, ...], access: PaidAccess[NativeClient] | TrialDetails) -> str:
    if isinstance(access, TrialDetails):
        return access.offer_title
    return next(value.title for value in plans if value.offer_key == access.markers.offer_key)


@dataclass(frozen=True)
class SubscriptionCard:
    access: PaidAccess[NativeClient] | TrialDetails = field(repr=False)
    offer_title: str
    position: int
    total: int
    previous_id: int | None = field(repr=False)
    next_id: int | None = field(repr=False)
    observed_at: datetime
    is_trial: bool = False
    client_ip: ClientIP | None = None
    urls: SubscriptionURLs | None = field(default=None, repr=False)


def project_urls(
    context: SubscriptionContext | None,
    shadowrocket: ShadowrocketLinks | None,
    before: NativeClientSummary | None,
    after: NativeClient,
) -> SubscriptionURLs | None:
    if context is None:
        return None
    if before is None or ip_identity(before) != ip_identity(after):
        shadowrocket = None
    with suppress(PanelError):
        return SubscriptionURLs.from_native(
            context.base, after.name, context.formats, context.delivery_formats, shadowrocket
        )
    return None


class CustomerSubscriptions:
    def __init__(
        self,
        panel: NativeSubscriptions,
        plans: PlanReader,
        trials: TrialReader | None = None,
        *,
        urls: URLReader | None = None,
        ip_reader: IPReader | None = None,
    ) -> None:
        self.panel, self.plans, self.trials = panel, plans, trials
        self.urls = urls
        self.ip_reader = ip_reader

    async def observed_ip(self, client: NativeClientSummary | None) -> ClientIP | None:
        if self.ip_reader is None or client is None:
            return None
        try:
            return await self.ip_reader.client_ip(client.id)
        except PanelError:
            # Optional observations do not make an otherwise readable card disappear.
            return None

    async def observed_urls(
        self, client: NativeClientSummary | None, formats: frozenset[str]
    ) -> tuple[SubscriptionContext | None, ShadowrocketLinks | None]:
        # Missing URL context must not hide otherwise readable access.
        # No old URL or native copy control is retained as a fallback.
        if not formats or self.urls is None or client is None:
            return None, None
        try:
            context = await self.urls.subscription_context()
        except PanelError:
            return None, None
        shadowrocket = None
        if "shadowrocket" in formats and "shadowrocket" in context.delivery_formats:
            with suppress(PanelError):
                shadowrocket = await self.urls.shadowrocket_links(client.id, client.name)
        return context, shadowrocket

    async def selected(
        self,
        actor_id: int,
        identifier: int | None,
        trial_ids: set[int],
        paid: PaidSubscriptions,
    ) -> PaidAccess[NativeClient] | TrialDetails | None:
        if identifier is None:
            return None
        if identifier in trial_ids and self.trials is not None:
            return await self.trials.get(actor_id, identifier)
        return await paid.get(actor_id, identifier)

    async def read(
        self,
        actor_id: int,
        client_id: int | None = None,
        *,
        formats: frozenset[str] = DEFAULT_VISIBLE,
    ) -> SubscriptionCard | None:
        positive(actor_id)
        if client_id is not None:
            positive(client_id)
        plans = await self.plans.read()
        service = PaidSubscriptions(self.panel, {value.marker: value.offer_key for value in plans})
        paid = await service.list(actor_id)
        trials = await self.trials.list(actor_id) if self.trials is not None else ()
        paid_clients = {value.client.id: value.client for value in paid}
        trial_clients = {value.id: value for value in trials}
        if paid_clients.keys() & trial_clients.keys() or len(trial_clients) != len(trials):
            raise CatalogChanged()
        listed = paid_clients | trial_clients
        identifiers = sorted(listed)
        # Recheck the exact card after listing; an old view/list is not current
        # owner proof. A stale requested ID never selects another subscription.
        identifier = client_id
        if identifier is None and identifiers:
            identifier = identifiers[0]
        is_trial = identifier in trial_clients
        before = listed.get(identifier) if identifier is not None else None
        context, shadowrocket = await self.observed_urls(before, formats)
        observed_ip = await self.observed_ip(before)
        selected = await self.selected(actor_id, identifier, set(trial_clients), service)
        if await self.plans.read() != plans:
            raise CatalogChanged()
        if selected is None:
            return None
        # A concurrent list/detail disagreement is unavailable, not an empty list
        # or a guessed successor. Refresh can request a new current observation.
        if selected.client.id not in identifiers:
            raise CatalogChanged()
        index = identifiers.index(selected.client.id)
        urls = project_urls(context, shadowrocket, before, selected.client)
        return SubscriptionCard(
            selected,
            offer_title(plans, selected),
            index + 1,
            len(identifiers),
            identifiers[index - 1] if index else None,
            identifiers[index + 1] if index + 1 < len(identifiers) else None,
            datetime.now(UTC),
            is_trial,
            matching_ip(before, selected.client, observed_ip),
            urls,
        )
