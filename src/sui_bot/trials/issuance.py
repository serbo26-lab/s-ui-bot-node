"""One first-trial mutation, with durable intent and read-only uncertain recovery."""

import secrets
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from sui_bot import remarks, warp_access
from sui_bot.catalog.binding.models import GroupReader, GroupUnavailable
from sui_bot.catalog.group_facts import REFERENCE, verified_group
from sui_bot.catalog.models import CatalogUnavailable
from sui_bot.features.models import FeatureUnavailable
from sui_bot.identifiers import positive
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.creation import NewClient, matches_created
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.orders.admission import require_clear
from sui_bot.orders.application.store import pending_for_actor
from sui_bot.orders.models import ActiveOrderConflict
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.reading import observe_clients
from sui_bot.trials import basis, store
from sui_bot.trials.models import Grant, Phase, TrialSettings, TrialUnavailable, has_owner
from sui_bot.users.store import reference_for_actor


class TrialPanel(GroupReader, Protocol):
    async def clients(self) -> tuple[NativeClientSummary, ...]: ...

    async def client(self, client_id: int) -> NativeClient: ...

    async def create_client(self, value: NewClient) -> None: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def target_for(
    telegram_id: int,
    config: TrialSettings,
    selected: basis.Basis,
    now: datetime,
    name: str,
) -> NewClient:
    terms = selected.period.terms
    return NewClient(
        name=name,
        desc=f"TGID={telegram_id} PLAN=trial TEST",
        group=selected.binding.group_name,
        expiry=int(now.timestamp()) + config.duration_days * 86400,
        volume=terms.quota_bytes or 0,
        autoReset=terms.auto_reset,
        resetDays=terms.reset_days or 0,
        nextReset=int(now.timestamp()) + terms.reset_days * 86400 if terms.reset_days else 0,
    )


def require_absent(values: tuple[NativeClientSummary, ...], telegram_id: int) -> None:
    if any(has_owner(value.desc, telegram_id) for value in values):
        raise TrialUnavailable()


@dataclass
class TrialMenuPage:
    """Read-only observations shared by one bounded menu page, never by issuance."""

    clients: tuple[NativeClientSummary, ...] | None = None
    ready_group: str | None = None


class TrialIssuance:
    def __init__(
        self,
        database: Database,
        panel: TrialPanel,
        panel_key: str,
        allowed: Callable[[int], bool],
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.panel, self.allowed, self.clock = database, panel, allowed, clock
        self.panel_key = REFERENCE.validate_python(panel_key)

    def authorize(self, telegram_id: int) -> None:
        positive(telegram_id)
        if not self.allowed(telegram_id):
            raise TrialUnavailable()

    async def existing(self, telegram_id: int) -> Grant | None:
        self.authorize(telegram_id)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            if await reference_for_actor(connection, telegram_id) is None:
                raise TrialUnavailable()
            return await store.latest(connection, telegram_id, self.panel_key)

    async def _local_preview(self, telegram_id: int) -> tuple[TrialSettings, basis.Basis]:
        self.authorize(telegram_id)
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            if await reference_for_actor(connection, telegram_id) is None:
                raise TrialUnavailable()
            config, selected = await store.source(connection, self.panel_key)
            if not await store.history_allows(
                connection, telegram_id, self.panel_key, config, to_timestamp(self.clock())
            ):
                raise TrialUnavailable()
        return config, selected

    async def preview(self, telegram_id: int) -> tuple[TrialSettings, basis.Basis]:
        return await self._check(telegram_id, TrialMenuPage())

    async def _check(
        self, telegram_id: int, page: TrialMenuPage
    ) -> tuple[TrialSettings, basis.Basis]:
        config, selected = await self._local_preview(telegram_id)
        if page.clients is None:
            page.clients = await observe_clients(self.panel)
        require_absent(page.clients, telegram_id)
        name = selected.binding.group_name
        if page.ready_group != name:
            await self.require_group(name)
            await warp_access.validate(self.database, self.panel, self.panel_key, "trial")
            page.ready_group = name
        self.authorize(telegram_id)
        return config, selected

    async def available(self, telegram_id: int, page: TrialMenuPage | None = None) -> bool:
        try:
            await self._check(telegram_id, page or TrialMenuPage())
        except (
            TrialUnavailable,
            PanelError,
            GroupUnavailable,
            CatalogUnavailable,
            FeatureUnavailable,
        ):
            return False
        return True

    async def prepare(self, telegram_id: int) -> Grant:
        existing = await self.existing(telegram_id)
        if existing is not None and existing.phase != Phase.ISSUED:
            return existing
        try:
            config, selected = await self.preview(telegram_id)
        except TrialUnavailable:
            sibling = await self.existing(telegram_id)
            if sibling is None:
                raise
            return sibling
        now = self.clock()
        target = target_for(telegram_id, config, selected, now, "sub_" + secrets.token_hex(16))
        source = store.source_json(config, selected)
        async with self.database.transaction() as connection:
            self.authorize(telegram_id)
            # A sibling may have reserved while native reads were in flight.
            existing = await store.latest(connection, telegram_id, self.panel_key)
            if existing is not None and existing.phase != Phase.ISSUED:
                return existing
            if source != store.source_json(*(await store.source(connection, self.panel_key))):
                raise TrialUnavailable()
            if not await store.history_allows(
                connection, telegram_id, self.panel_key, config, to_timestamp(now)
            ):
                if existing is None:
                    raise TrialUnavailable()
                return existing
            owner = await reference_for_actor(connection, telegram_id)
            if owner is None:
                raise TrialUnavailable()
            try:
                await require_clear(connection, owner)
            except ActiveOrderConflict:
                raise TrialUnavailable() from None
            return await store.reserve(
                connection,
                telegram_id,
                self.panel_key,
                uuid4().hex,
                target,
                source,
                to_timestamp(now),
            )

    async def require_group(self, name: str) -> list[int] | None:
        group = await verified_group(self.panel, self.panel_key, name, self.database, "trial")
        if not group.ready:
            raise TrialUnavailable()
        return group.local_ids

    async def issue(self, telegram_id: int) -> Grant:
        grant = await self.prepare(telegram_id)
        if grant.phase == Phase.ISSUED:
            return grant
        if grant.phase != Phase.RESERVED:
            return await self.reconcile(telegram_id)
        claimed = await self.claim_reserved(telegram_id)
        if claimed is not None:
            # A failed Save response may follow a committed client. Keep the
            # started attempt and inspect; never resend it.
            with suppress(PanelError):
                await self.panel.create_client(claimed.target)
        current = await self.existing(telegram_id)
        if current is not None and current.phase == Phase.RESERVED:
            return current
        return await self.reconcile(telegram_id)

    async def claim_reserved(self, telegram_id: int) -> Grant | None:
        observed = await observe_clients(self.panel)
        grant = await self.existing(telegram_id)
        if grant is None or grant.phase != Phase.RESERVED:
            return None
        require_absent(observed, telegram_id)
        if any(value.name == grant.target.name for value in observed):
            raise TrialUnavailable()
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            config, selected = await store.source(connection, self.panel_key)
        ids = await self.require_group(selected.binding.group_name)
        selection = await warp_access.validate(self.database, self.panel, self.panel_key, "trial")
        selected_source = store.source_json(config, selected)
        now = self.clock()
        target = grant.target
        if selected_source != grant.source or target.expiry <= int(now.timestamp()):
            target = target_for(telegram_id, config, selected, now, target.name)
        async with self.database.transaction() as connection:
            self.authorize(telegram_id)
            if await pending_for_actor(connection, telegram_id, self.panel_key):
                raise TrialUnavailable()
            if selected_source != store.source_json(
                *(await store.source(connection, self.panel_key))
            ):
                raise TrialUnavailable()
            if not await store.history_allows(
                connection,
                telegram_id,
                self.panel_key,
                config,
                to_timestamp(now),
                excluding=grant.id,
            ):
                raise TrialUnavailable()
            label = await remarks.desired(connection, "trial", target.name, self.panel_key)
            target = target.model_copy(
                update={
                    "remark": label,
                    "local_ids": ids,
                    "warp": await warp_access.desired(
                        connection, self.panel_key, "trial", selection
                    ),
                }
            )
            refreshed = await store.refresh_reserved(connection, grant, target, selected_source)
            if refreshed is None or not await store.claim(connection, refreshed):
                return None
        return Grant(
            id=refreshed.id,
            telegram_id=refreshed.telegram_id,
            phase=Phase.STARTED,
            target=refreshed.target,
            source=refreshed.source,
            client_id=refreshed.client_id,
            created_at=refreshed.created_at,
            sequence=refreshed.sequence,
        )

    async def reconcile(self, telegram_id: int) -> Grant:
        grant = await self.existing(telegram_id)
        if grant is None or grant.phase == Phase.RESERVED:
            raise TrialUnavailable()
        if grant.phase == Phase.ISSUED:
            return grant
        confirmed = None
        try:
            named = [
                value
                for value in await observe_clients(self.panel)
                if value.name == grant.target.name
            ]
            if len(named) == 1:
                client = NativeClient.model_validate(await self.panel.client(named[0].id))
                if (
                    client.id == named[0].id
                    and client.created_at == named[0].created_at
                    and client.created_at > 0
                    and matches_created(client, grant.target)
                ):
                    confirmed = client
        except PanelError:
            pass
        async with self.database.transaction() as connection:
            self.authorize(telegram_id)
            issued = await store.result(connection, grant, confirmed, at=self.clock())
            if issued and confirmed:
                await warp_access.remember(connection, self.panel_key, confirmed, grant.target.warp)
                await remarks.remember(connection, self.panel_key, confirmed, grant.target.remark)
            result = await store.latest(connection, telegram_id, self.panel_key)
        if result is None:
            raise TrialUnavailable()
        return result
