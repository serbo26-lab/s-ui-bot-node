"""Resources start explicitly and close in reverse order, including failed startup."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import httpx

from sui_bot.integrations.platega.client import PlategaClient
from sui_bot.payments.inbox.repository import CallbackInbox
from sui_bot.payments.reconciliation.repository import ReconciliationWork
from sui_bot.payments.reconciliation.service import ProviderReconciler
from sui_bot.payments.runtime.http import CallbackHandler, CallbackServer
from sui_bot.payments.runtime.settings import PaymentRuntimeSettings
from sui_bot.payments.runtime.worker import ReconciliationWorker
from sui_bot.storage.database import Database


async def close_stack(stack: AsyncExitStack) -> None:
    closing = asyncio.create_task(stack.aclose(), name="payment-runtime-close")
    try:
        await asyncio.shield(closing)
    except asyncio.CancelledError:
        await closing
        raise


class PaymentRuntime:
    def __init__(
        self,
        settings: PaymentRuntimeSettings,
        database: Database,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings, self.database, self.transport = settings, database, transport
        self.client: PlategaClient | None = None
        self.worker: ReconciliationWorker | None = None
        self.server: CallbackServer | None = None
        self.stack: AsyncExitStack | None = None
        self.lock = asyncio.Lock()

    async def start(self) -> None:
        async with self.lock:
            if self.stack is not None:
                raise RuntimeError("The payment runtime is already running")
            stack = AsyncExitStack()
            try:
                try:
                    credentials = self.settings.provider.credentials()
                except OSError, ValueError:
                    raise RuntimeError("Payment credential configuration is unavailable") from None
                client = PlategaClient(
                    self.settings.provider, transport=self.transport, credentials=credentials
                )
                stack.push_async_callback(client.aclose)
                work = ReconciliationWork(self.database, credentials.merchant_id)
                worker = ReconciliationWorker(
                    ProviderReconciler(work, client), self.settings.worker
                )
                stack.push_async_callback(worker.stop)
                server = None
                if self.settings.http is not None:
                    intake_db = Database(
                        self.database.path, busy_timeout_ms=self.settings.http.busy_timeout_ms
                    )
                    inbox = CallbackInbox(intake_db, credentials)
                    handler = CallbackHandler(inbox, self.settings.http, worker.wake)
                    server = CallbackServer(handler, self.settings.http)
                    stack.push_async_callback(server.stop)
                    await server.start()
                await worker.start()
            except BaseException:
                await close_stack(stack)
                raise
            self.client, self.worker, self.server, self.stack = client, worker, server, stack

    async def stop(self) -> None:
        async with self.lock:
            stack, self.stack = self.stack, None
            try:
                if stack is not None:
                    await close_stack(stack)
            finally:
                self.client = self.worker = self.server = None


@asynccontextmanager
async def payment_runtime(
    settings: PaymentRuntimeSettings | None, database: Database
) -> AsyncIterator[PaymentRuntime | None]:
    if settings is None:
        yield None
        return
    runtime = PaymentRuntime(settings, database)
    try:
        await runtime.start()
        yield runtime
    finally:
        await runtime.stop()
