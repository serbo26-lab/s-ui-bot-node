"""Apply a purchase through native save and recover by reading its exact target."""

import secrets
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from pydantic import ValidationError

from sui_bot import remarks, warp_access
from sui_bot.catalog.binding.models import GroupReader
from sui_bot.catalog.group_facts import REFERENCE, verified_group
from sui_bot.integrations.panel.errors import PanelError
from sui_bot.integrations.panel.native.creation import NewClient, matches_created
from sui_bot.integrations.panel.native.models import NativeClient, NativeClientSummary
from sui_bot.integrations.panel.native.trial_conversion import TrialConversion, trial_fingerprint
from sui_bot.orders.application import edits, source, store
from sui_bot.orders.application.models import Application, ApplicationPhase, ApplicationUnavailable
from sui_bot.orders.application.source import PurchaseSource
from sui_bot.orders.models import Order
from sui_bot.payments.refunds import blocks_service
from sui_bot.storage.database import Database
from sui_bot.storage.timestamps import to_timestamp
from sui_bot.subscriptions.reading import NativeSubscriptions, observe_clients
from sui_bot.trials.models import Phase
from sui_bot.trials.reading import owned, same_identity
from sui_bot.trials.retention import past_retention

DAY = 86400


class PurchasePanel(NativeSubscriptions, GroupReader, Protocol):
    async def create_client(self, value: NewClient) -> None: ...

    async def convert_trial(self, before: TrialConversion, value: NewClient) -> None: ...


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_client(selected: PurchaseSource, name: str, now: datetime) -> NewClient:
    purchased = selected.snapshot
    terms = purchased.terms
    starts = int(now.timestamp())
    try:
        return NewClient(
            name=name,
            desc=(
                f"TGID={selected.actor_id} PLAN={purchased.offer_key} "
                f"PERIOD={purchased.period_key} PERIOD_DAYS={terms.days}"
            ),
            group=selected.binding.group_name,
            expiry=starts + terms.days * DAY,
            volume=terms.quota_bytes or 0,
            autoReset=terms.auto_reset,
            resetDays=terms.reset_days or 0,
            nextReset=starts + terms.reset_days * DAY if terms.reset_days else 0,
        )
    except ValidationError:
        raise ApplicationUnavailable() from None


def check_separate_purchase(
    selected: PurchaseSource, name: str, listed: tuple[NativeClientSummary, ...]
) -> None:
    if any(client.name == name for client in listed):
        raise ApplicationUnavailable()
    grant = selected.last_trial
    window = selected.snapshot.target.expired_trial
    if grant is None:
        if window is not None:
            raise ApplicationUnavailable()
        return
    if grant.phase in {Phase.STARTED, Phase.RECOVERY}:
        raise ApplicationUnavailable()
    candidates = (c for c in listed if c.id == grant.client_id or c.name == grant.target.name)
    if window is None:
        if any(not same_identity(c, grant) or owned(c, grant) for c in candidates):
            raise ApplicationUnavailable()
        return
    if not past_retention(
        window.expiry, window.retention_days, to_timestamp(selected.order.created_at) // 1_000_000
    ):
        raise ApplicationUnavailable()
    # A removed trial needs no action. Never bypass a changed or re-used identity.
    if any(
        not owned(client, grant)
        or trial_fingerprint(client) != window.client_fingerprint
        or client.expiry != window.expiry
        for client in candidates
    ):
        raise ApplicationUnavailable()


def conversion_for(original: NativeClient | None) -> TrialConversion | None:
    try:
        return TrialConversion.observe(original) if original else None
    except ValidationError:
        raise ApplicationUnavailable() from None


class PaidPurchase:
    def __init__(
        self,
        database: Database,
        panel: PurchasePanel,
        panel_key: str,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.database, self.panel, self.clock = database, panel, clock
        self.panel_key = REFERENCE.validate_python(panel_key)

    async def run(self, order_id: str, customer_ref: str) -> Application:
        async with self.database.connect() as connection:
            await connection.execute("BEGIN")
            order = await source.funded_order(connection, order_id, customer_ref)
            existing = await store.read(connection, order.id)
            if existing is None and await blocks_service(connection, order.id):
                raise ApplicationUnavailable()
            selected = (
                await source.purchase(connection, order, self.panel_key)
                if existing is None
                else None
            )
        if selected is None:
            if (
                existing is None
                or existing.panel_key != self.panel_key
                or order.snapshot.kind.value != "purchase"
            ):
                raise ApplicationUnavailable()
            return await self.recover(order, existing)

        name = selected.snapshot.target.client_name or "sub_" + secrets.token_hex(16)
        original, ids = await self.check_destination(selected, name)
        scope = "plan:" + selected.snapshot.offer_key
        selection = await warp_access.validate(self.database, self.panel, self.panel_key, scope)
        conversion = conversion_for(original)
        async with self.database.transaction() as connection:
            saved = await store.read(connection, order.id)
            send = saved is None
            if saved is None:
                if await source.purchase(connection, order, self.panel_key) != selected:
                    raise ApplicationUnavailable()
                now = self.clock()
                profiles = await warp_access.desired(
                    connection, self.panel_key, scope, selection, original
                )
                label = await remarks.desired(
                    connection,
                    "plan:" + selected.snapshot.offer_key,
                    name,
                    self.panel_key,
                    original,
                )
                saved = await store.claim(
                    connection,
                    order,
                    selected.actor_id,
                    self.panel_key,
                    new_client(selected, name, now).model_copy(
                        update={"remark": label, "local_ids": ids, "warp": profiles}
                    ),
                    conversion=conversion,
                    at=now,
                )
        target = saved.target
        if not isinstance(target, NewClient):
            raise ApplicationUnavailable()
        if send:
            command = (
                self.panel.convert_trial(saved.conversion, target)
                if saved.conversion is not None
                else self.panel.create_client(target)
            )
            await edits.send(self.database, edits.Operation.APPLICATION, order.id, command)
            async with self.database.connect() as connection:
                saved = await store.require(connection, order.id)
        return await self.recover(order, saved)

    async def check_destination(
        self, selected: PurchaseSource, name: str
    ) -> tuple[NativeClient | None, list[int] | None]:
        group = await verified_group(
            self.panel,
            self.panel_key,
            selected.binding.group_name,
            self.database,
            "plan:" + selected.binding.offer_key,
        )
        if not group.ready:
            raise ApplicationUnavailable()
        if selected.snapshot.target.client_id is not None:
            original = await self.conversion_source(selected)
            ids = group.local_ids
            if ids is None and selected.last_trial and selected.last_trial.target.local_ids:
                ids = []
            return original, ids
        check_separate_purchase(selected, name, await observe_clients(self.panel))
        return None, group.local_ids

    async def conversion_source(self, selected: PurchaseSource) -> NativeClient:
        target, grant = selected.snapshot.target, selected.last_trial
        if grant is None or target.client_id is None or grant.client_id != target.client_id:
            raise ApplicationUnavailable()
        card = await self.panel.client(target.client_id)
        if (
            not owned(card, grant)
            or card.name != target.client_name
            or trial_fingerprint(card) != target.client_fingerprint
        ):
            raise ApplicationUnavailable()
        return card

    async def recover(self, order: Order, saved: Application) -> Application:
        if saved.panel_key != self.panel_key:
            raise ApplicationUnavailable()
        if saved.phase == ApplicationPhase.APPLIED or not saved.can_readback:
            return saved
        card = await self.observed_client(saved)
        async with self.database.transaction() as connection:
            return await store.result(connection, order, card, at=self.clock())

    async def observed_client(self, saved: Application) -> NativeClient | None:
        target, conversion = saved.target, saved.conversion
        if not isinstance(target, NewClient):
            raise ApplicationUnavailable()
        try:
            if conversion is not None:
                card = await self.panel.client(conversion.client_id)
                return card if conversion.applied(card, target) else None
            identifiers = [
                value.id for value in await observe_clients(self.panel) if value.name == target.name
            ]
            if len(identifiers) == 1:
                client = await self.panel.client(identifiers[0])
                if client.id == identifiers[0] and matches_created(client, target):
                    return client
        except PanelError:
            pass
        return None
