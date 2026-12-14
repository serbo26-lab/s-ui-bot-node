"""Bounded callback wakeups are hints; durable due work remains authoritative."""

import asyncio
import logging
from contextlib import suppress
from uuid import UUID

from sui_bot.integrations.platega.models import identifier
from sui_bot.payments.reconciliation.models import LeaseLost
from sui_bot.payments.reconciliation.service import ProviderReconciler
from sui_bot.payments.runtime.settings import ReconciliationWorkerSettings

LOGGER = logging.getLogger(__name__)


class ReconciliationWorker:
    def __init__(
        self, reconciler: ProviderReconciler, settings: ReconciliationWorkerSettings
    ) -> None:
        self.reconciler, self.settings = reconciler, settings
        self.task: asyncio.Task[None] | None = None
        self.targets: dict[UUID, None] = {}
        self.changed = asyncio.Event()

    def wake(self, transaction_id: UUID) -> None:
        target = identifier(transaction_id)
        if target in self.targets or len(self.targets) < self.settings.wake_limit:
            self.targets[target] = None
            self.changed.set()

    async def start(self) -> None:
        if self.task is not None:
            raise RuntimeError("The payment worker is already running")
        started = asyncio.Event()
        self.task = asyncio.create_task(self._run(started), name="payment-reconciliation")
        await started.wait()

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            try:
                with suppress(asyncio.CancelledError):
                    await self.task
            finally:
                self.task = None
                self.targets.clear()
                self.changed.clear()

    async def _one(self, target: UUID | None) -> bool:
        try:
            result = await self.reconciler.run(target)
            if target is not None and result is None:
                current = await self.reconciler.work.get(target)
                if (
                    current is not None
                    and current.completed_generation < current.requested_generation
                ):
                    self.wake(target)
            return result is not None
        except LeaseLost:
            return False
        except Exception as error:
            LOGGER.warning(
                "Payment reconciliation retained pending work (%s)", type(error).__name__
            )
            return False

    async def cycle(self) -> None:
        selected = tuple(self.targets)[: self.settings.batch_size - 1]
        for target in selected:
            self.targets.pop(target, None)
            await self._one(target)
        for _ in range(self.settings.batch_size - len(selected)):
            if not await self._one(None):
                break

    async def _run(self, started: asyncio.Event) -> None:
        started.set()
        while True:
            self.changed.clear()
            await self.cycle()
            # A callback burst cannot turn the durable scan into a busy loop.
            await asyncio.sleep(1)
            if self.targets or self.changed.is_set():
                continue
            with suppress(TimeoutError):
                await asyncio.wait_for(self.changed.wait(), self.settings.interval_seconds - 1)
